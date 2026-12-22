import pandas as pd
import numpy as np
from scipy.stats import power_divergence, chisquare

def chi2_test_two_sample(test_count: int,
                         control_count: int,
                         test_ratio: float = 0.5):
    """
    Perform a chi-square test comparing two groups' observed sizes against expected ratios.

    Parameters:
        test_count (int): Observed sample size in the test group.
        control_count (int): Observed sample size in the control group.
        test_ratio (float): Expected proportion of total samples allocated to the test group (0 < test_ratio < 1).

    Returns:
        pd.DataFrame: DataFrame with columns ['group', 'observed', 'expected', 'relative_diff'].
        dict: Summary containing:
            - 'chi2_stat': Chi-square statistic
            - 'p_value': p-value of the test
            - 'significance': '有显著差异' if p_value <= 0.05 else '没有显著差异'
    """
    total = test_count + control_count
    expected_test = total * test_ratio
    expected_control = total * (1 - test_ratio)

    chi2_stat, p_value = power_divergence(
        f_obs=[test_count, control_count],
        f_exp=[expected_test, expected_control]
    )
    significance = '显著' if p_value < 0.05 else '不显著'

    obs = np.array([test_count, control_count])
    exp = np.array([expected_test, expected_control])
    rel_diff = (obs - exp) / exp

    df = pd.DataFrame({
        'group': ['test', 'control'],
        'observed': obs,
        'expected': exp,
        'relative_diff': rel_diff
    })

    return df, {
        'chi2_stat': chi2_stat,
        'p_value': p_value,
        'significance': significance
    }

def chi2_test_multigroup(data: pd.DataFrame,
                         group_col: str,
                         count_col: str,
                         expected_ratios: list):
    """
    Perform a chi-square test across multiple groups (e.g., SRM check).

    Parameters:
        data (pd.DataFrame): Input DataFrame containing group labels and counts.
        group_col (str): Column name in `data` for the group labels.
        count_col (str): Column name in `data` for observed counts (e.g., unique user IDs).
        expected_ratios (list of float): Expected allocation ratios for each group (must sum to 1).

    Returns:
        pd.DataFrame: DataFrame indexed by group labels with columns ['observed', 'expected', 'relative_diff'].
        dict: Summary containing:
            - 'chi2_stat': Chi-square statistic
            - 'p_value': p-value of the test
            - 'significance': '有显著差异' if p_value < 0.05 else '没有显著差异'
    """
    # Aggregate observed counts
    agg = data.groupby(group_col)[count_col].sum()
    total = agg.sum()

    exp = np.array(expected_ratios) * total
    obs = agg.values

    chi2_stat, p_value = chisquare(f_obs=obs, f_exp=exp)
    significance = '显著' if p_value < 0.05 else '不显著'
    rel_diff = (obs - exp) / exp

    df = pd.DataFrame({
        'observed': obs,
        'expected': exp,
        'relative_diff': rel_diff
    }, index=agg.index)

    return df, {
        'chi2_stat': chi2_stat,
        'p_value': p_value,
        'significance': significance
    }
