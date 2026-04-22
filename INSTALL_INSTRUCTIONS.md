# Installation Instructions

## Python Packages

Install all required packages using one of these methods:

### Method 1: Using requirements.txt (Recommended)
```bash
pip install -r requirements.txt
```

### Method 2: Install individually
```bash
pip install Flask==3.0.0
pip install pyodbc==5.0.1
pip install Werkzeug==3.0.1
pip install python-dotenv==1.0.0
```

## System Requirements

### For SQL Server Connection (Windows):

1. **ODBC Driver for SQL Server**
   - Download from: https://docs.microsoft.com/en-us/sql/connect/odbc/download-odbc-driver-for-sql-server
   - Recommended: ODBC Driver 17 for SQL Server or ODBC Driver 18 for SQL Server
   - The app will try multiple drivers automatically

2. **SQL Server**
   - Make sure SQL Server is running
   - Database name: `photography_studio`
   - Server name: your local SQL Server instance

## Verify Installation

After installing, verify packages are installed:
```bash
pip list | findstr -i "flask pyodbc werkzeug dotenv"
```

Or test in Python:
```python
import flask
import pyodbc
import werkzeug
import dotenv
print("All packages installed successfully!")
```

## Configuration

Create a local `.env` file from `.env.example` and update it for your machine.

The app uses environment variables:
- `DB_SERVER` - SQL Server name (default: `localhost\SQLEXPRESS`)
- `DB_NAME` - Database name (default: photography_studio)
- `ODBC_DRIVER` - ODBC driver name (default: ODBC Driver 17 for SQL Server)
- `DB_TRUSTED_CONNECTION` - Windows authentication toggle (default: `yes`)
- `DB_USER` - SQL Server username (optional, uses Windows Auth if not set)
- `DB_PASS` - SQL Server password (optional)
- `SECRET_KEY` - Flask secret key (default: provided in code)

## Run the Application

```bash
python app.py
```

The app will start at: http://127.0.0.1:5000

