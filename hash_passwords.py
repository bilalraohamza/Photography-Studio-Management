# hash_passwords.py
import os

import pyodbc
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash

load_dotenv()


def get_env_value(*names, default=None):
    for name in names:
        value = os.environ.get(name)
        if value:
            return value
    return default


def normalize_odbc_driver(driver_name):
    if not driver_name:
        return 'ODBC Driver 17 for SQL Server'
    driver_name = driver_name.strip()
    if driver_name.startswith('{') and driver_name.endswith('}'):
        return driver_name[1:-1].strip()
    return driver_name


def build_connection_string():
    driver = normalize_odbc_driver(
        get_env_value('ODBC_DRIVER', 'DRIVER', default='ODBC Driver 17 for SQL Server')
    )
    server = get_env_value('DB_SERVER', 'SERVER', default=r'localhost\SQLEXPRESS')
    database = get_env_value('DB_NAME', 'DATABASE', default='photography_studio')
    trusted_connection = get_env_value(
        'DB_TRUSTED_CONNECTION',
        'Trusted_Connection',
        default='yes',
    )
    username = get_env_value('DB_USER', 'UID', 'USER')
    password = get_env_value('DB_PASS', 'PWD', 'PASSWORD')

    if username and password:
        return (
            f"DRIVER={{{driver}}};SERVER={server};DATABASE={database};"
            f"UID={username};PWD={password};"
        )

    return (
        f"DRIVER={{{driver}}};SERVER={server};DATABASE={database};"
        f"Trusted_Connection={trusted_connection};"
    )


conn = pyodbc.connect(build_connection_string())
cur = conn.cursor()

# Clients
cur.execute("SELECT client_id, password FROM dbo.clients")
rows = cur.fetchall()
for r in rows:
    cid = r[0]
    pwd = r[1]
    # skip if looks like already hashed
    if pwd and (pwd.startswith('pbkdf2:') or len(pwd) > 60):
        print(f"Skipping client {cid} (looks hashed)")
        continue
    hashed = generate_password_hash(pwd)
    cur.execute("UPDATE dbo.clients SET password = ? WHERE client_id = ?", (hashed, cid))
    print(f"Updated client {cid}")

# Photographers
cur.execute("SELECT photographer_id, password FROM dbo.photographers")
rows = cur.fetchall()
for r in rows:
    pid = r[0]
    pwd = r[1]
    if pwd and (pwd.startswith('pbkdf2:') or len(pwd) > 60):
        print(f"Skipping photographer {pid}")
        continue
    hashed = generate_password_hash(pwd)
    cur.execute("UPDATE dbo.photographers SET password = ? WHERE photographer_id = ?", (hashed, pid))
    print(f"Updated photographer {pid}")

# Managers
cur.execute("SELECT manager_id, password FROM dbo.managers")
rows = cur.fetchall()
for r in rows:
    mid = r[0]
    pwd = r[1]
    if pwd and (pwd.startswith('pbkdf2:') or len(pwd) > 60):
        print(f"Skipping manager {mid}")
        continue
    hashed = generate_password_hash(pwd)
    cur.execute("UPDATE dbo.managers SET password = ? WHERE manager_id = ?", (hashed, mid))
    print(f"Updated manager {mid}")

conn.commit()
cur.close()
conn.close()
print("Done hashing.")
