from dinodedupe.output import point, space, topic


def test_points_and_topics_are_spaced(capsys):
    point("first")                 # the first message has no empty line before it
    point("second")
    print("  belongs to second")
    topic()
    point("new topic")
    point("next point")
    assert capsys.readouterr().out == (
        "first\n"
        "\n"
        "second\n"
        "  belongs to second\n"
        "\n\n"
        "new topic\n"
        "\n"
        "next point\n")


def test_errors_go_to_stderr_with_the_same_spacing(capsys):
    point("done")
    point("Error: something", err=True)
    captured = capsys.readouterr()
    assert captured.out == "done\n"
    assert captured.err == "\nError: something\n"


def test_progress_bar_gets_the_same_space(capsys):
    point("first")
    topic()
    space()                        # a progress bar follows on stderr
    point("after the bar")
    captured = capsys.readouterr()
    assert captured.out == "first\n\nafter the bar\n"
    assert captured.err == "\n\n"
