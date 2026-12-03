import pytest

from utils.validators import validate_question


@pytest.mark.parametrize("question", ["", "  \t", "x" * 2001])
def test_reject_invalid_questions(question):
    with pytest.raises(ValueError):
        validate_question(question)


def test_accept_and_trim_question():
    assert validate_question("  What is revenue?  ") == "What is revenue?"
    assert len(validate_question("x" * 2000)) == 2000
