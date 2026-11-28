"""Schema for the raw trials table: what valid raw data must look like."""

import pandera.pandas as pa
from pandera import Check

DATE_PATTERN = r"^\d{4}-\d{2}(-\d{2})?$"  # "2020-08" or "2020-08-22"

raw_schema = pa.DataFrameSchema(
    {
        "nct_id": pa.Column(str, Check.str_matches(r"^NCT\d{8}$"), unique=True),
        "overall_status": pa.Column(
            str, Check.isin(["COMPLETED", "TERMINATED", "WITHDRAWN"])
        ),
        "start_date": pa.Column(str, Check.str_matches(DATE_PATTERN), nullable=True),
        "primary_completion_date": pa.Column(
            str, Check.str_matches(DATE_PATTERN), nullable=True
        ),
        "allocation": pa.Column(
            str, Check.isin(["RANDOMIZED", "NON_RANDOMIZED", "NA"]), nullable=True
        ),
        "masking": pa.Column(
            str,
            Check.isin(["NONE", "SINGLE", "DOUBLE", "TRIPLE", "QUADRUPLE"]),
            nullable=True,
        ),
        "enrollment_count": pa.Column(
            float, Check.in_range(0, 1_000_000), nullable=True
        ),
        "enrollment_type": pa.Column(
            str, Check.isin(["ACTUAL", "ESTIMATED"]), nullable=True
        ),
        "num_sites": pa.Column(int, Check.ge(0)),
        "sex": pa.Column(str, Check.isin(["ALL", "FEMALE", "MALE"]), nullable=True),
    },
    strict=False,  # other columns are allowed; we only check the ones listed
)
