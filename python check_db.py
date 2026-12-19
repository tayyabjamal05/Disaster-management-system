import sqlite3

conn = sqlite3.connect("disaster_ai.db")
cur = conn.cursor()

cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
tables = [t[0] for t in cur.fetchall()]
print("Tables:", tables)

for t in tables:
    print("\n---", t, "---")
    cur.execute(f"SELECT * FROM {t} LIMIT 10")
    for row in cur.fetchall():
        print(row)

conn.close()