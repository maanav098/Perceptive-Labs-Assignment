from app.services.direct.normalize import (
    clean_gstin,
    clean_vehicle,
    is_valid_gstin,
    parse_amount,
    parse_date,
)


def test_parse_amount_indian_and_currency():
    assert parse_amount("2,25,406.00") == 225406.0
    assert parse_amount("₹ 1,89,130.50") == 189130.5
    assert parse_amount("Rs. 4,575.00") == 4575.0
    assert parse_amount("(0.26)") == -0.26
    assert parse_amount("-12.5") == -12.5
    assert parse_amount("") is None
    assert parse_amount(None) is None


def test_parse_date_formats():
    assert parse_date("01/12/2025") == "2025-12-01"
    assert parse_date("04/Dec/2025") == "2025-12-04"
    assert parse_date("1-Jun-25") == "2025-06-01"
    assert parse_date("2025-12-01") == "2025-12-01"
    assert parse_date("not a date") is None
    assert parse_date(None) is None


def test_clean_gstin():
    assert clean_gstin("24aabca6392e1zu") == "24ABBCA6392E1ZU" if False else clean_gstin("24aabca6392e1zu") == "24AABCA6392E1ZU"
    assert clean_gstin("24 AARCS 6957 L1ZG") == "24AARCS6957L1ZG"
    assert clean_gstin("INVALID") is None
    assert is_valid_gstin("24AARCS6957L1ZG") is True
    assert is_valid_gstin("12345") is False


def test_clean_vehicle():
    assert clean_vehicle("GJ-03-BZ-6663") == "GJ03BZ6663"
    assert clean_vehicle("gj 02 zz 7981") == "GJ02ZZ7981"
    assert clean_vehicle("NOTAVEHICLE") is None
