# config.py
class Config:
    SECRET_KEY = 'your_secret_key_here'
    @staticmethod
    def get_connection_string():
        return (
            "DRIVER={ODBC Driver 17 for SQL Server};"
            "SERVER=localhost\\SQLEXPRESS;"
            "DATABASE=photography_studio;"
            "Trusted_Connection=yes;"
        )
