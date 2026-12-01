"""Development seed configuration tests."""

import pytest

from edupilot_api.dev_seed import SUBJECT_ENV_VARS, load_seed_subjects


def test_load_seed_subjects_requires_all_subjects() -> None:
    with pytest.raises(RuntimeError, match="Missing required OIDC seed subject") as error:
        load_seed_subjects({})

    assert all(name in str(error.value) for name in SUBJECT_ENV_VARS)


def test_load_seed_subjects_strips_values_and_preserves_account_order() -> None:
    environment = {
        SUBJECT_ENV_VARS[0]: " admin-id ",
        SUBJECT_ENV_VARS[1]: " maya-id ",
        SUBJECT_ENV_VARS[2]: " daniel-id ",
    }

    assert load_seed_subjects(environment) == ("admin-id", "maya-id", "daniel-id")
