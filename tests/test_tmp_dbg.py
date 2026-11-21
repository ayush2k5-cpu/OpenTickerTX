import tests.test_mood as m


def test_dbg(con, tmp_path):
    try:
        m.overview.__wrapped__(con, tmp_path)
    except AssertionError:
        pass
    print(con.execute("SELECT status, error FROM refresh_runs").fetchall())
