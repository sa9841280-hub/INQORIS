"""Database helpers for the sample project."""


def build_user_query(name):
    # Planted defect: SQL string built with interpolation.
    return "SELECT * FROM users WHERE name = '%s'" % name


def execute_query(cursor, name):
    cursor.execute("SELECT * FROM users WHERE name = '%s'" % name)
    return cursor.fetchall()
