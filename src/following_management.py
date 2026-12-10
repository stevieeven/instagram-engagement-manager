"""Read-only analytics for accounts observed in following snapshots."""
import pandas as pd


def get_following_directory(audience: pd.DataFrame) -> pd.DataFrame:
    directory = audience.loc[
        audience['in_latest_following_snapshot'].eq(1)
    ].copy()
    return directory.sort_values('username', key=lambda s: s.str.lower())


def calculate_following_metrics(audience: pd.DataFrame) -> dict:
    directory = get_following_directory(audience)
    mutual = directory['in_latest_follower_snapshot'].eq(1)
    absent = directory['follower_membership_status'].eq('CONFIRMED_ABSENT')
    return {
        'observed_following': len(directory),
        'observed_mutual': int(mutual.sum()),
        'following_only_observed': int((~mutual).sum()),
        'confirmed_non_mutual': int(absent.sum()),
        'unverified_follower_membership': int(directory['follower_membership_status'].eq('UNVERIFIED').sum()),
        'unknown_follower_membership': int(directory['follower_membership_status'].eq('UNKNOWN').sum()),
        'whitelisted': int(directory['is_following_whitelisted'].eq(1).sum()),
        'unverified_following': int(audience['following_membership_status'].eq('UNVERIFIED').sum()),
    }


def filter_following_directory(
        directory: pd.DataFrame,
        relationship: str = 'ALL',
        search: str = '',
        whitelisted_only: bool = False,
) -> pd.DataFrame:
    filters = {
        'ALL': pd.Series(True, index=directory.index, dtype=bool),
        'MUTUAL_OBSERVED': directory['in_latest_follower_snapshot'].eq(1),
        'FOLLOWING_ONLY_OBSERVED': directory['in_latest_follower_snapshot'].eq(0),
        'CONFIRMED_NON_MUTUAL': directory['follower_membership_status'].eq('CONFIRMED_ABSENT'),
        'UNVERIFIED': directory['follower_membership_status'].eq('UNVERIFIED'),
        'UNKNOWN': directory['follower_membership_status'].eq('UNKNOWN'),
    }
    if relationship not in filters:
        raise ValueError(f'Unsupported relationship: {relationship}')
    mask = filters[relationship]
    if search.strip():
        mask = mask & directory['username'].str.contains(search.strip(), case=False, regex=False, na=False)
    if whitelisted_only:
        mask = mask & directory['is_following_whitelisted'].eq(1)
    return directory.loc[mask].copy()
