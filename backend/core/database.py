from django.db import DatabaseError, connection


def database_connected() -> bool:
    """One local database round trip; never contact a provider or LLM."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            return cursor.fetchone() == (1,)
    except DatabaseError:
        connection.close()
        return False
