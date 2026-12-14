from app.growth.sex import resolve_sex


def test_resolve_sex_variants():
    assert resolve_sex("Male", None) == "M"
    assert resolve_sex(" f ", None) == "F"
    assert resolve_sex("Boy", None) == "M"
    assert resolve_sex("nonbinary", None) is None
    assert resolve_sex(None, None) is None
    assert resolve_sex("Male", "F") == "F"
