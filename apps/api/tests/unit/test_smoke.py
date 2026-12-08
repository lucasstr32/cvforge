def test_reports_core_is_importable() -> None:
    import reports_core

    assert reports_core.__name__ == "reports_core"


def test_reports_app_is_importable() -> None:
    import reports_app

    assert reports_app.__name__ == "reports_app"
