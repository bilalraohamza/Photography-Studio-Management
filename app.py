"""
Photography Studio Management System - Fixed Flask Application
Fixed Issues:
- ✅ Proper DB connection management with context managers
- ✅ All missing routes added
- ✅ Enhanced error handling
- ✅ Performance optimizations

SERVER: configurable via environment
DATABASE: photography_studio
"""

from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
from contextlib import contextmanager  # ← ADDED THIS (was missing)
from datetime import datetime, timedelta, date
import pyodbc
import os
from dotenv import load_dotenv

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

# Initialize Flask app
app = Flask(__name__)

# Configuration
app.config['SECRET_KEY'] = get_env_value('SECRET_KEY', default='photography_studio_secret_key_change_in_production_2025')
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(hours=3)
app.config['DB_SERVER'] = os.environ.get('DB_SERVER', 'DESKTOP-2CLL4K4')  # ← YOUR SERVER
app.config['DB_NAME'] = os.environ.get('DB_NAME', 'photography_studio')
app.config['ODBC_DRIVER'] = os.environ.get('ODBC_DRIVER', 'ODBC Driver 17 for SQL Server')
app.config['DB_USER'] = os.environ.get('DB_USER', None)
app.config['DB_PASS'] = os.environ.get('DB_PASS', None)
# Backward-compatible overrides for shared `.env` files and generic defaults.
app.config['DB_SERVER'] = get_env_value('DB_SERVER', 'SERVER', default=r'localhost\SQLEXPRESS')
app.config['DB_NAME'] = get_env_value('DB_NAME', 'DATABASE', default='photography_studio')
app.config['ODBC_DRIVER'] = normalize_odbc_driver(
    get_env_value('ODBC_DRIVER', 'DRIVER', default='ODBC Driver 17 for SQL Server')
)
app.config['DB_USER'] = get_env_value('DB_USER', 'UID', 'USER')
app.config['DB_PASS'] = get_env_value('DB_PASS', 'PWD', 'PASSWORD')
app.config['DB_TRUSTED_CONNECTION'] = get_env_value(
    'DB_TRUSTED_CONNECTION',
    'Trusted_Connection',
    default='yes',
)

# make a callable now() available in all templates
app.jinja_env.globals['now'] = lambda: datetime.now()
app.jinja_env.globals['timedelta'] = timedelta  # Add this line - makes timedelta available in templates

# ============================================
# DATABASE CONNECTION CONTEXT MANAGER
# ============================================
@contextmanager
def get_db_cursor():
    """Safe database cursor with automatic connection cleanup"""
    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        if not conn:
            raise Exception("Database connection failed")
        cursor = conn.cursor()
        yield cursor
        conn.commit()
    except Exception as e:
        if conn:
            conn.rollback()
        raise e
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

def get_db_connection():
    """Get database connection with fallback strategies"""
    server = app.config['DB_SERVER']
    database = app.config['DB_NAME']
    driver = app.config['ODBC_DRIVER']
    username = app.config['DB_USER']
    password = app.config['DB_PASS']
    trusted_connection = app.config.get('DB_TRUSTED_CONNECTION', 'yes')
    
    print(f"[DB] Connecting to: {server}/{database}")
    
    # Strategy 1: Windows Authentication with ODBC Driver 17
    try:
        conn_str = (
            f"DRIVER={{{driver}}};SERVER={server};DATABASE={database};"
            f"Trusted_Connection={trusted_connection};"
        )
        conn = pyodbc.connect(conn_str, timeout=5)
        print("[DB] ✓ Connected (Windows Auth + ODBC Driver 17)")
        return conn
    except pyodbc.Error as e:
        print(f"[DB] Strategy 1 failed: {e}")
    
    # Strategy 2: Fallback to SQL Server driver
    try:
        conn_str = (
            f"DRIVER={{SQL Server}};SERVER={server};DATABASE={database};"
            f"Trusted_Connection={trusted_connection};"
        )
        conn = pyodbc.connect(conn_str, timeout=5)
        print("[DB] ✓ Connected (Windows Auth + SQL Server driver)")
        return conn
    except pyodbc.Error as e:
        print(f"[DB] Strategy 2 failed: {e}")
    
    # Strategy 3: SQL Authentication (if credentials provided)
    if username and password:
        try:
            conn_str = f"DRIVER={{{driver}}};SERVER={server};DATABASE={database};UID={username};PWD={password};"
            conn = pyodbc.connect(conn_str, timeout=5)
            print("[DB] ✓ Connected (SQL Authentication)")
            return conn
        except pyodbc.Error as e:
            print(f"[DB] Strategy 3 failed: {e}")
    
    print("[DB] ✗✗✗ All connection attempts failed!")
    return None

# ============================================
# UTILITY FUNCTIONS
# ============================================
def create_notification(user_type, user_id, message, notification_type, related_booking_id=None):
    """Create notification for user"""
    try:
        with get_db_cursor() as cursor:
            cursor.execute(
                """INSERT INTO notifications (user_type, user_id, message, notification_type, related_booking_id, is_read)
                VALUES (?, ?, ?, ?, ?, 0)""",
                (user_type, user_id, message, notification_type, related_booking_id)
            )
    except Exception as e:
        print(f"[Notification Error] {e}")

def check_double_booking(photographer_id, shoot_date, shoot_time, exclude_booking_id=None):
    """Check if photographer already has booking at this time"""
    try:
        with get_db_cursor() as cursor:
            query = """SELECT 1 FROM bookings 
                      WHERE photographer_id = ? AND shoot_date = ? AND shoot_time = ?
                      AND final_status NOT IN ('Cancelled', 'Rejected')"""
            params = [photographer_id, shoot_date, shoot_time]
            if exclude_booking_id:
                query += " AND booking_id != ?"
                params.append(exclude_booking_id)
            cursor.execute(query, params)
            return cursor.fetchone() is not None
    except:
        return False

# ============================================
# AUTHENTICATION DECORATORS
# ============================================
def login_required(f):
    """Ensure user is logged in"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please log in to access this page.', 'warning')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def role_required(role):
    """Check user has required role"""
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'role' not in session or session['role'] != role:
                flash('Access denied. Insufficient permissions.', 'danger')
                return redirect(url_for('index'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator

# ============================================
# CONTEXT PROCESSOR
# ============================================
@app.context_processor
def inject_common_stats():
    """Provide common variables to all templates"""
    stats = {
        'pending_approvals': 0,
        'total_revenue': 0.0,
        'total_clients': 0,
        'total_photographers': 0,
        'total_bookings': 0,
        'unread_notifications': 0
    }
    
    try:
        with get_db_cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM photographers WHERE approval_status = 'Pending'")
            stats['pending_approvals'] = cursor.fetchone()[0]
            
            cursor.execute("SELECT SUM(amount) FROM payments WHERE payment_status = 'Paid'")
            result = cursor.fetchone()[0]
            stats['total_revenue'] = float(result) if result else 0.0
            
            cursor.execute("SELECT COUNT(*) FROM clients WHERE is_active = 1")
            stats['total_clients'] = cursor.fetchone()[0]
            
            cursor.execute("SELECT COUNT(*) FROM photographers WHERE approval_status = 'Approved'")
            stats['total_photographers'] = cursor.fetchone()[0]
            
            cursor.execute("SELECT COUNT(*) FROM bookings")
            stats['total_bookings'] = cursor.fetchone()[0]
            
            if 'user_id' in session and 'role' in session:
                cursor.execute(
                    "SELECT COUNT(*) FROM notifications WHERE user_type = ? AND user_id = ? AND is_read = 0",
                    (session['role'].capitalize(), session['user_id'])
                )
                stats['unread_notifications'] = cursor.fetchone()[0]
    except Exception as e:
        print(f"[Context Processor Error] {e}")
    
    return stats

# ============================================
# HOME & AUTH ROUTES
# ============================================
@app.route('/')
def index():
    """Landing page"""
    return render_template('index.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    """User registration"""
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        first_name = request.form.get('first_name')
        last_name = request.form.get('last_name')
        email = request.form.get('email')
        phone = request.form.get('phone', '')
        role = request.form.get('role')
        
        if not all([username, password, first_name, last_name, email, role]):
            flash('All required fields must be filled.', 'danger')
            return redirect(url_for('register'))
        
        hashed_password = generate_password_hash(password)
        
        try:
            with get_db_cursor() as cursor:
                # Check duplicates
                cursor.execute("SELECT username FROM clients WHERE username = ? OR email = ?", (username, email))
                if cursor.fetchone():
                    flash('Username or email already exists.', 'warning')
                    return redirect(url_for('register'))
                
                cursor.execute("SELECT username FROM photographers WHERE username = ? OR email = ?", (username, email))
                if cursor.fetchone():
                    flash('Username or email already exists.', 'warning')
                    return redirect(url_for('register'))
                
                if role == 'client':
                    cursor.execute(
                        """INSERT INTO clients (username, password, first_name, last_name, email, phone, registration_date, is_active)
                        VALUES (?, ?, ?, ?, ?, ?, ?, 1)""",
                        (username, hashed_password, first_name, last_name, email, phone, date.today())
                    )
                elif role == 'photographer':
                    specialization = request.form.get('specialization', 'General Photography')
                    portfolio_url = request.form.get('portfolio_url', '')
                    bio = request.form.get('bio', '')
                    
                    cursor.execute(
                        """INSERT INTO photographers (username, password, first_name, last_name, email, phone,
                        specialization, portfolio_url, bio, hire_date, approval_status, status)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Pending', 'Active')""",
                        (username, hashed_password, first_name, last_name, email, phone,
                         specialization, portfolio_url, bio, date.today())
                    )
                
                flash('Registration successful! Please log in.', 'success')
                return redirect(url_for('login'))
        except Exception as e:
            print(f"[Registration Error] {e}")
            flash('Registration failed. Please try again.', 'danger')
    
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    """User login"""
    if request.method == 'POST':
        identifier = request.form.get('username')
        password = request.form.get('password')
        role = request.form.get('role')
        
        if not all([identifier, password, role]):
            flash('All fields are required.', 'danger')
            return redirect(url_for('login'))
        
        try:
            with get_db_cursor() as cursor:
                user = None
                
                if role == 'client':
                    cursor.execute(
                        "SELECT client_id, username, password, first_name, last_name, email FROM clients WHERE username = ? OR email = ?",
                        (identifier, identifier)
                    )
                    user = cursor.fetchone()
                elif role == 'photographer':
                    cursor.execute(
                        "SELECT photographer_id, username, password, first_name, last_name, email, approval_status FROM photographers WHERE username = ? OR email = ?",
                        (identifier, identifier)
                    )
                    user = cursor.fetchone()
                    if user and user[6] != 'Approved':
                        flash('Your account is pending approval.', 'warning')
                        return redirect(url_for('login'))
                elif role == 'manager':
                    cursor.execute(
                        "SELECT manager_id, username, password, full_name, email FROM managers WHERE username = ? OR email = ?",
                        (identifier, identifier)
                    )
                    user = cursor.fetchone()
                
                if user:
                    # Support both hashed and plain-text passwords for demo data
                    password_valid = False
                    stored_password = user[2]
                    
                    if len(stored_password) < 60:
                        # Plain text password (demo data)
                        password_valid = (password == stored_password)
                    else:
                        # Hashed password
                        password_valid = check_password_hash(stored_password, password)
                    
                    if password_valid:
                        session.permanent = True
                        session['user_id'] = user[0]
                        session['username'] = user[1]
                        session['role'] = role
                        
                        if role == 'manager':
                            session['full_name'] = user[3]
                            session['email'] = user[4]
                        else:
                            session['first_name'] = user[3]
                            session['last_name'] = user[4]
                            session['email'] = user[5]
                        
                        flash(f'Welcome back, {user[1]}!', 'success')
                        
                        if role == 'client':
                            return redirect(url_for('client_dashboard'))
                        elif role == 'photographer':
                            return redirect(url_for('photographer_dashboard'))
                        else:
                            return redirect(url_for('manager_dashboard'))
                
                flash('Invalid credentials.', 'danger')
        except Exception as e:
            print(f"[Login Error] {e}")
            flash('Login failed. Please try again.', 'danger')
    
    return render_template('login.html')

@app.route('/logout')
def logout():
    """Logout user"""
    session.clear()
    flash('You have been logged out.', 'info')
    return redirect(url_for('index'))

# ============================================
# CLIENT ROUTES
# ============================================
@app.route('/client/dashboard')
@login_required
@role_required('client')
def client_dashboard():
    """Client dashboard"""
    try:
        with get_db_cursor() as cursor:
            client_id = session['user_id']
            
            # Get booking stats
            cursor.execute("SELECT final_status FROM bookings WHERE client_id = ?", (client_id,))
            all_statuses = [row[0] for row in cursor.fetchall()]
            
            pending_bookings = sum(1 for s in all_statuses if s == 'Pending')
            completed_bookings = sum(1 for s in all_statuses if s == 'Completed')
            
            # Recent bookings
            cursor.execute("""
                SELECT TOP 5 b.booking_id, b.shoot_date, b.shoot_time,
                       p.first_name + ' ' + p.last_name as photographer_name,
                       st.type_name, b.final_status
                FROM bookings b
                JOIN photographers p ON b.photographer_id = p.photographer_id
                JOIN shoot_types st ON b.shoot_type_id = st.shoot_type_id
                WHERE b.client_id = ?
                ORDER BY b.created_at DESC
            """, (client_id,))
            recent_bookings = cursor.fetchall()
            
            # Notifications
            cursor.execute("""
                SELECT TOP 5 notification_id, message, notification_type, created_at, is_read
                FROM notifications
                WHERE user_type = 'Client' AND user_id = ?
                ORDER BY created_at DESC
            """, (client_id,))
            notifications = cursor.fetchall()
            
            return render_template('client_dashboard.html',
                                 recent_bookings=recent_bookings,
                                 notifications=notifications,
                                 pending_bookings=pending_bookings,
                                 completed_bookings=completed_bookings,
                                 total_bookings=len(all_statuses))
    except Exception as e:
        print(f"[Client Dashboard Error] {e}")
        return render_template('client_dashboard.html',
                             recent_bookings=[], notifications=[],
                             pending_bookings=0, completed_bookings=0, total_bookings=0)

@app.route('/book_session', methods=['GET', 'POST'])
@login_required
@role_required('client')
def book_session():
    """Book a photo session"""
    if request.method == 'POST':
        try:
            with get_db_cursor() as cursor:
                photographer_id = request.form.get('photographer_id')
                shoot_type_id = request.form.get('shoot_type_id')
                shoot_date = request.form.get('shoot_date')
                shoot_time = request.form.get('shoot_time')
                location = request.form.get('location', '')
                notes = request.form.get('notes', '')
                
                if not all([photographer_id, shoot_type_id, shoot_date, shoot_time]):
                    flash('Required fields are missing.', 'danger')
                    return redirect(url_for('book_session'))
                
                # Get duration
                cursor.execute("SELECT duration_hours FROM shoot_types WHERE shoot_type_id = ?", (shoot_type_id,))
                duration_row = cursor.fetchone()
                if not duration_row:
                    flash('Invalid shoot type.', 'danger')
                    return redirect(url_for('book_session'))
                
                duration = duration_row[0]
                
                # Check double booking
                if check_double_booking(int(photographer_id), shoot_date, shoot_time):
                    flash('Photographer already booked at this time.', 'warning')
                    return redirect(url_for('book_session'))
                
                # Create booking
                cursor.execute("""
                    INSERT INTO bookings (client_id, photographer_id, shoot_type_id, booking_date,
                                        shoot_date, shoot_time, duration_hours, location, notes,
                                        client_confirmation, photographer_confirmation, final_status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'Confirmed', 'Pending', 'Pending')
                """, (session['user_id'], int(photographer_id), int(shoot_type_id), date.today(),
                      shoot_date, shoot_time, duration, location, notes))
                
                # Get booking ID
                cursor.execute("SELECT @@IDENTITY")
                booking_id = int(cursor.fetchone()[0])
                
                create_notification('Photographer', int(photographer_id),
                                  f'New booking request from {session["first_name"]} {session["last_name"]}',
                                  'Booking', booking_id)
                
                flash('Booking request submitted!', 'success')
                return redirect(url_for('my_bookings'))
        except Exception as e:
            print(f"[Booking Error] {e}")
            flash('Booking failed. Please try again.', 'danger')
    
    # GET request
    try:
        with get_db_cursor() as cursor:
            cursor.execute("""
                SELECT photographer_id, first_name + ' ' + last_name as name, specialization
                FROM photographers
                WHERE approval_status = 'Approved' AND status = 'Active'
                ORDER BY first_name
            """)
            photographers = cursor.fetchall()
            
            cursor.execute("""
                SELECT shoot_type_id, type_name, base_price, duration_hours, description
                FROM shoot_types ORDER BY type_name
            """)
            shoot_types = cursor.fetchall()
            
            return render_template('book_session.html', photographers=photographers, shoot_types=shoot_types)
    except Exception as e:
        print(f"[Book Session Error] {e}")
        flash('Failed to load data.', 'danger')
        return render_template('book_session.html', photographers=[], shoot_types=[])

@app.route('/my_bookings')
@login_required
@role_required('client')
def my_bookings():
    """View client bookings"""
    try:
        with get_db_cursor() as cursor:
            cursor.execute("""
                SELECT b.booking_id, b.shoot_date, b.shoot_time, b.duration_hours,
                       p.first_name + ' ' + p.last_name as photographer_name,
                       st.type_name, st.base_price, b.location,
                       b.client_confirmation, b.photographer_confirmation, b.final_status, b.notes
                FROM bookings b
                JOIN photographers p ON b.photographer_id = p.photographer_id
                JOIN shoot_types st ON b.shoot_type_id = st.shoot_type_id
                WHERE b.client_id = ?
                ORDER BY b.shoot_date DESC
            """, (session['user_id'],))
            bookings = cursor.fetchall()
            return render_template('my_bookings.html', bookings=bookings)
    except Exception as e:
        print(f"[My Bookings Error] {e}")
        return render_template('my_bookings.html', bookings=[])

@app.route('/cancel_booking/<int:booking_id>', methods=['POST'])
@login_required
@role_required('client')
def cancel_booking(booking_id):
    """Cancel a booking"""
    try:
        with get_db_cursor() as cursor:
            cursor.execute(
                "UPDATE bookings SET final_status = 'Cancelled' WHERE booking_id = ? AND client_id = ?",
                (booking_id, session['user_id'])
            )
            flash('Booking cancelled successfully.', 'success')
    except Exception as e:
        print(f"[Cancel Booking Error] {e}")
        flash('Cancellation failed.', 'danger')
    
    return redirect(url_for('my_bookings'))

@app.route('/make_payment/<int:booking_id>', methods=['GET', 'POST'])
@login_required
@role_required('client')
def make_payment(booking_id):
    """Make payment for booking"""
    if request.method == 'POST':
        try:
            with get_db_cursor() as cursor:
                amount = float(request.form.get('amount'))
                payment_method = request.form.get('payment_method')
                transaction_id = request.form.get('transaction_id', '')
                
                cursor.execute("""
                    INSERT INTO payments (booking_id, amount, payment_date, payment_method,
                                        payment_status, transaction_id)
                    VALUES (?, ?, ?, ?, 'Paid', ?)
                """, (booking_id, amount, date.today(), payment_method, transaction_id))
                
                flash('Payment submitted successfully!', 'success')
                return redirect(url_for('my_bookings'))
        except Exception as e:
            print(f"[Payment Error] {e}")
            flash('Payment failed.', 'danger')
    
    # GET request
    try:
        with get_db_cursor() as cursor:
            cursor.execute("""
                SELECT b.booking_id, b.shoot_date, st.type_name, st.base_price,
                       p.first_name + ' ' + p.last_name as photographer_name
                FROM bookings b
                JOIN shoot_types st ON b.shoot_type_id = st.shoot_type_id
                JOIN photographers p ON b.photographer_id = p.photographer_id
                WHERE b.booking_id = ? AND b.client_id = ?
            """, (booking_id, session['user_id']))
            booking = cursor.fetchone()
            
            if not booking:
                flash('Booking not found.', 'danger')
                return redirect(url_for('my_bookings'))
            
            return render_template('make_payment.html', booking=booking)
    except Exception as e:
        print(f"[Make Payment Error] {e}")
        return redirect(url_for('my_bookings'))

@app.route('/give_feedback/<int:booking_id>', methods=['GET', 'POST'])
@login_required
@role_required('client')
def give_feedback(booking_id):
    """Submit feedback"""
    if request.method == 'POST':
        try:
            with get_db_cursor() as cursor:
                rating = int(request.form.get('rating'))
                comment = request.form.get('comment', '')
                
                cursor.execute("""
                    SELECT photographer_id FROM bookings
                    WHERE booking_id = ? AND client_id = ?
                """, (booking_id, session['user_id']))
                result = cursor.fetchone()
                
                if not result:
                    flash('Invalid booking.', 'danger')
                    return redirect(url_for('my_bookings'))
                
                photographer_id = result[0]
                
                cursor.execute("""
                    INSERT INTO feedback (booking_id, client_id, photographer_id, rating, comment)
                    VALUES (?, ?, ?, ?, ?)
                """, (booking_id, session['user_id'], photographer_id, rating, comment))
                
                flash('Thank you for your feedback!', 'success')
                return redirect(url_for('my_bookings'))
        except Exception as e:
            print(f"[Feedback Error] {e}")
            flash('Feedback submission failed.', 'danger')
    
    # GET request
    try:
        with get_db_cursor() as cursor:
            cursor.execute("""
                SELECT b.booking_id, b.shoot_date, st.type_name,
                       p.first_name + ' ' + p.last_name as photographer_name, b.final_status
                FROM bookings b
                JOIN shoot_types st ON b.shoot_type_id = st.shoot_type_id
                JOIN photographers p ON b.photographer_id = p.photographer_id
                WHERE b.booking_id = ? AND b.client_id = ?
            """, (booking_id, session['user_id']))
            booking = cursor.fetchone()
            
            if not booking:
                flash('Booking not found.', 'danger')
                return redirect(url_for('my_bookings'))
            
            return render_template('give_feedback.html', booking=booking)
    except Exception as e:
        print(f"[Give Feedback Error] {e}")
        return redirect(url_for('my_bookings'))

@app.route('/client/payments')
@login_required
@role_required('client')
def client_payments():
    """Client payment history"""
    try:
        with get_db_cursor() as cursor:
            cursor.execute("""
                SELECT p.payment_id, b.booking_id, p.payment_date, st.type_name,
                       p.amount, p.payment_method, p.payment_status, p.transaction_id
                FROM payments p
                JOIN bookings b ON p.booking_id = b.booking_id
                JOIN shoot_types st ON b.shoot_type_id = st.shoot_type_id
                WHERE b.client_id = ?
                ORDER BY p.payment_date DESC
            """, (session['user_id'],))
            payments = cursor.fetchall()
            return render_template('client_payments.html', payments=payments)
    except Exception as e:
        print(f"[Client Payments Error] {e}")
        return render_template('client_payments.html', payments=[])

# ============================================
# PHOTOGRAPHER ROUTES
# ============================================
@app.route('/photographer/dashboard')
@login_required
@role_required('photographer')
def photographer_dashboard():
    """Photographer dashboard"""
    try:
        with get_db_cursor() as cursor:
            photographer_id = session['user_id']
            
            cursor.execute("SELECT COUNT(*) FROM bookings WHERE photographer_id = ?", (photographer_id,))
            total_bookings = cursor.fetchone()[0]
            
            cursor.execute("""
                SELECT COUNT(*) FROM bookings
                WHERE photographer_id = ? AND photographer_confirmation = 'Pending'
            """, (photographer_id,))
            pending_confirmations = cursor.fetchone()[0]
            
            cursor.execute("""
                SELECT COUNT(*) FROM bookings
                WHERE photographer_id = ? AND final_status = 'Completed'
            """, (photographer_id,))
            completed_shoots = cursor.fetchone()[0]
            
            cursor.execute("""
                SELECT AVG(CAST(rating AS FLOAT)), COUNT(*) FROM feedback WHERE photographer_id = ?
            """, (photographer_id,))
            rating_data = cursor.fetchone()
            avg_rating = round(rating_data[0], 1) if rating_data[0] else 0.0
            total_reviews = rating_data[1]
            
            # Upcoming bookings
            cursor.execute("""
                SELECT TOP 5 b.booking_id, b.shoot_date, b.shoot_time,
                       c.first_name + ' ' + c.last_name as client_name,
                       st.type_name, b.location, b.photographer_confirmation
                FROM bookings b
                JOIN clients c ON b.client_id = c.client_id
                JOIN shoot_types st ON b.shoot_type_id = st.shoot_type_id
                WHERE b.photographer_id = ? AND b.shoot_date >= ?
                ORDER BY b.shoot_date, b.shoot_time
            """, (photographer_id, date.today()))
            upcoming_bookings = cursor.fetchall()
            
            # Notifications
            cursor.execute("""
                SELECT TOP 5 notification_id, message, notification_type, created_at, is_read
                FROM notifications
                WHERE user_type = 'Photographer' AND user_id = ?
                ORDER BY created_at DESC
            """, (photographer_id,))
            notifications = cursor.fetchall()
            
            return render_template('photographer_dashboard.html',
                                 total_bookings=total_bookings,
                                 pending_confirmations=pending_confirmations,
                                 completed_shoots=completed_shoots,
                                 avg_rating=avg_rating,
                                 total_reviews=total_reviews,
                                 upcoming_bookings=upcoming_bookings,
                                 notifications=notifications)
    except Exception as e:
        print(f"[Photographer Dashboard Error] {e}")
        return render_template('photographer_dashboard.html',
                             total_bookings=0, pending_confirmations=0,
                             completed_shoots=0, avg_rating=0, total_reviews=0,
                             upcoming_bookings=[], notifications=[])

@app.route('/photographer/bookings')
@login_required
@role_required('photographer')
def photographer_bookings():
    """View photographer bookings"""
    try:
        with get_db_cursor() as cursor:
            cursor.execute("""
                SELECT b.booking_id, b.shoot_date, b.shoot_time, b.duration_hours,
                       c.first_name + ' ' + c.last_name as client_name, c.phone, c.email,
                       st.type_name, st.base_price, b.location,
                       b.client_confirmation, b.photographer_confirmation, b.final_status, b.notes
                FROM bookings b
                JOIN clients c ON b.client_id = c.client_id
                JOIN shoot_types st ON b.shoot_type_id = st.shoot_type_id
                WHERE b.photographer_id = ?
                ORDER BY b.shoot_date DESC
            """, (session['user_id'],))
            bookings = cursor.fetchall()
            return render_template('photographer_bookings.html', bookings=bookings)
    except Exception as e:
        print(f"[Photographer Bookings Error] {e}")
        return render_template('photographer_bookings.html', bookings=[])

@app.route('/confirm_booking/<int:booking_id>', methods=['POST'])
@login_required
@role_required('photographer')
def confirm_booking(booking_id):
    """Confirm a booking request"""
    try:
        with get_db_cursor() as cursor:
            cursor.execute("""
                UPDATE bookings 
                SET photographer_confirmation = 'Confirmed', final_status = 'Confirmed' 
                WHERE booking_id = ? AND photographer_id = ?
            """, (booking_id, session['user_id']))
            flash('Booking confirmed!', 'success')
    except Exception as e:
        print(f"[Confirm Booking Error] {e}")
        flash('Confirmation failed.', 'danger')
    
    return redirect(url_for('photographer_bookings'))

@app.route('/reject_booking/<int:booking_id>', methods=['POST'])
@login_required
@role_required('photographer')
def reject_booking(booking_id):
    """Reject a booking request"""
    try:
        with get_db_cursor() as cursor:
            reason = request.form.get('reason', '')
            cursor.execute("""
                UPDATE bookings 
                SET photographer_confirmation = 'Rejected', final_status = 'Rejected', notes = ? 
                WHERE booking_id = ? AND photographer_id = ?
            """, (reason, booking_id, session['user_id']))
            flash('Booking rejected.', 'info')
    except Exception as e:
        print(f"[Reject Booking Error] {e}")
        flash('Rejection failed.', 'danger')
    
    return redirect(url_for('photographer_bookings'))

@app.route('/complete_booking/<int:booking_id>', methods=['POST'])
@login_required
@role_required('photographer')
def complete_booking(booking_id):
    """Mark booking as completed"""
    try:
        with get_db_cursor() as cursor:
            cursor.execute("""
                UPDATE bookings 
                SET final_status = 'Completed' 
                WHERE booking_id = ? AND photographer_id = ?
            """, (booking_id, session['user_id']))
            flash('Booking marked as completed!', 'success')
    except Exception as e:
        print(f"[Complete Booking Error] {e}")
        flash('Failed to complete booking.', 'danger')
    
    return redirect(url_for('photographer_bookings'))

@app.route('/photographer/availability', methods=['GET', 'POST'])
@login_required
@role_required('photographer')
def photographer_availability():
    """Manage photographer availability"""
    if request.method == 'POST':
        try:
            with get_db_cursor() as cursor:
                available_date = request.form.get('available_date')
                start_time = request.form.get('start_time')
                end_time = request.form.get('end_time')
                notes = request.form.get('notes', '')
                
                if not all([available_date, start_time, end_time]):
                    flash('Date and time are required.', 'danger')
                    return redirect(url_for('photographer_availability'))
                
                cursor.execute("""
                    INSERT INTO availability (photographer_id, available_date, start_time, end_time, is_available, notes)
                    VALUES (?, ?, ?, ?, 1, ?)
                """, (session['user_id'], available_date, start_time, end_time, notes))
                
                flash('Availability added successfully!', 'success')
                return redirect(url_for('photographer_availability'))
        except Exception as e:
            print(f"[Availability Error] {e}")
            flash('Failed to add availability.', 'danger')
    
    try:
        with get_db_cursor() as cursor:
            cursor.execute("""
                SELECT availability_id, available_date, start_time, end_time, is_available, notes
                FROM availability
                WHERE photographer_id = ?
                ORDER BY available_date DESC, start_time
            """, (session['user_id'],))
            availability_slots = cursor.fetchall()
            return render_template('photographer_availability.html', availability_slots=availability_slots)
    except Exception as e:
        print(f"[Photographer Availability Error] {e}")
        return render_template('photographer_availability.html', availability_slots=[])

@app.route('/delete_availability/<int:availability_id>', methods=['POST'])
@login_required
@role_required('photographer')
def delete_availability(availability_id):
    """Delete availability slot"""
    try:
        with get_db_cursor() as cursor:
            cursor.execute("""
                DELETE FROM availability 
                WHERE availability_id = ? AND photographer_id = ?
            """, (availability_id, session['user_id']))
            flash('Availability slot deleted.', 'success')
    except Exception as e:
        print(f"[Delete Availability Error] {e}")
        flash('Failed to delete availability.', 'danger')
    
    return redirect(url_for('photographer_availability'))

@app.route('/photographer/feedback')
@login_required
@role_required('photographer')
def photographer_feedback():
    """View feedback received"""
    try:
        with get_db_cursor() as cursor:
            cursor.execute("""
                SELECT f.feedback_id, f.rating, f.comment, f.response, f.created_at,
                       c.first_name + ' ' + c.last_name as client_name,
                       b.booking_id, b.shoot_date
                FROM feedback f
                JOIN clients c ON f.client_id = c.client_id
                JOIN bookings b ON f.booking_id = b.booking_id
                WHERE f.photographer_id = ?
                ORDER BY f.created_at DESC
            """, (session['user_id'],))
            feedbacks = cursor.fetchall()
            return render_template('photographer_feedback.html', feedbacks=feedbacks)
    except Exception as e:
        print(f"[Photographer Feedback Error] {e}")
        return render_template('photographer_feedback.html', feedbacks=[])

@app.route('/respond_feedback/<int:feedback_id>', methods=['POST'])
@login_required
@role_required('photographer')
def respond_feedback(feedback_id):
    """Respond to client feedback"""
    try:
        with get_db_cursor() as cursor:
            response = request.form.get('response')
            cursor.execute("""
                UPDATE feedback 
                SET response = ?, responded_at = ? 
                WHERE feedback_id = ? AND photographer_id = ?
            """, (response, datetime.now(), feedback_id, session['user_id']))
            flash('Response submitted!', 'success')
    except Exception as e:
        print(f"[Respond Feedback Error] {e}")
        flash('Response failed.', 'danger')
    
    return redirect(url_for('photographer_feedback'))

# ============================================
# MANAGER ROUTES
# ============================================
@app.route('/manager/dashboard')
@login_required
@role_required('manager')
def manager_dashboard():
    """Manager dashboard"""
    try:
        with get_db_cursor() as cursor:
            # Pending photographers
            cursor.execute("""
                SELECT photographer_id, first_name + ' ' + last_name as name, email, specialization, created_at
                FROM photographers
                WHERE approval_status = 'Pending'
                ORDER BY created_at DESC
            """)
            pending_photographers = cursor.fetchall()
            
            # Recent activities
            cursor.execute("""
                SELECT TOP 10 'Booking' as activity_type,
                       'Booking #' + CAST(booking_id AS NVARCHAR) + ' - ' + final_status as description,
                       created_at
                FROM bookings
                ORDER BY created_at DESC
            """)
            recent_activities = cursor.fetchall()
            
            return render_template('manager_dashboard.html',
                                 pending_list=pending_photographers,
                                 pending_photographers=pending_photographers,
                                 recent_activities=recent_activities)
    except Exception as e:
        print(f"[Manager Dashboard Error] {e}")
        return render_template('manager_dashboard.html',
                             pending_list=[], pending_photographers=[], recent_activities=[])

@app.route('/manager/manage_photographers')
@login_required
@role_required('manager')
def manage_photographers():
    """Manage photographers"""
    try:
        with get_db_cursor() as cursor:
            cursor.execute("""
                SELECT p.photographer_id, p.first_name + ' ' + p.last_name as name,
                       p.email, p.phone, p.specialization, p.approval_status, p.status,
                       p.hire_date, p.created_at,
                       (SELECT COUNT(*) FROM bookings WHERE photographer_id = p.photographer_id) as total_bookings,
                       (SELECT AVG(CAST(rating AS FLOAT)) FROM feedback WHERE photographer_id = p.photographer_id) as avg_rating
                FROM photographers p
                ORDER BY p.created_at DESC
            """)
            photographers = cursor.fetchall()
            return render_template('manage_photographers.html', photographers=photographers)
    except Exception as e:
        print(f"[Manage Photographers Error] {e}")
        return render_template('manage_photographers.html', photographers=[])

@app.route('/manager/approve_photographer/<int:photographer_id>', methods=['POST'])
@login_required
@role_required('manager')
def approve_photographer(photographer_id):
    """Approve photographer registration"""
    try:
        with get_db_cursor() as cursor:
            cursor.execute("""
                UPDATE photographers
                SET approval_status = 'Approved', approved_by = ?, approval_date = ?
                WHERE photographer_id = ?
            """, (session['user_id'], datetime.now(), photographer_id))
            
            create_notification('Photographer', photographer_id,
                              'Congratulations! Your account has been approved.',
                              'Approval')
            
            flash('Photographer approved successfully!', 'success')
    except Exception as e:
        print(f"[Approve Photographer Error] {e}")
        flash('Approval failed.', 'danger')
    
    return redirect(url_for('manage_photographers'))

@app.route('/manager/reject_photographer/<int:photographer_id>', methods=['POST'])
@login_required
@role_required('manager')
def reject_photographer(photographer_id):
    """Reject photographer registration"""
    try:
        with get_db_cursor() as cursor:
            cursor.execute("""
                UPDATE photographers
                SET approval_status = 'Rejected', approved_by = ?, approval_date = ?
                WHERE photographer_id = ?
            """, (session['user_id'], datetime.now(), photographer_id))
            
            create_notification('Photographer', photographer_id,
                              'Your account registration has been declined.',
                              'Approval')
            
            flash('Photographer registration rejected.', 'info')
    except Exception as e:
        print(f"[Reject Photographer Error] {e}")
        flash('Rejection failed.', 'danger')
    
    return redirect(url_for('manage_photographers'))

@app.route('/manager/manage_clients')
@login_required
@role_required('manager')
def manage_clients():
    """View all clients"""
    try:
        with get_db_cursor() as cursor:
            cursor.execute("""
                SELECT c.client_id, c.first_name + ' ' + c.last_name as name,
                       c.email, c.phone, c.registration_date, c.is_active,
                       (SELECT COUNT(*) FROM bookings WHERE client_id = c.client_id) as total_bookings,
                       (SELECT SUM(amount) FROM payments p
                        JOIN bookings b ON p.booking_id = b.booking_id
                        WHERE b.client_id = c.client_id AND p.payment_status = 'Paid') as total_spent
                FROM clients c
                ORDER BY c.registration_date DESC
            """)
            clients = cursor.fetchall()
            return render_template('manage_clients.html', clients=clients)
    except Exception as e:
        print(f"[Manage Clients Error] {e}")
        return render_template('manage_clients.html', clients=[])

@app.route('/manager/manage_bookings')
@login_required
@role_required('manager')
def manage_bookings():
    """View all bookings"""
    try:
        with get_db_cursor() as cursor:
            cursor.execute("""
                SELECT b.booking_id, b.shoot_date, b.shoot_time,
                       c.first_name + ' ' + c.last_name as client_name,
                       p.first_name + ' ' + p.last_name as photographer_name,
                       st.type_name, st.base_price, b.location,
                       b.client_confirmation, b.photographer_confirmation, b.final_status,
                       b.created_at
                FROM bookings b
                JOIN clients c ON b.client_id = c.client_id
                JOIN photographers p ON b.photographer_id = p.photographer_id
                JOIN shoot_types st ON b.shoot_type_id = st.shoot_type_id
                ORDER BY b.created_at DESC
            """)
            bookings = cursor.fetchall()
            return render_template('manage_bookings.html', bookings=bookings)
    except Exception as e:
        print(f"[Manage Bookings Error] {e}")
        return render_template('manage_bookings.html', bookings=[])

@app.route('/manager/manage_payments')
@login_required
@role_required('manager')
def manage_payments():
    """View all payments"""
    try:
        with get_db_cursor() as cursor:
            cursor.execute("""
                SELECT p.payment_id, b.booking_id,
                       c.first_name + ' ' + c.last_name as client_name,
                       ph.first_name + ' ' + ph.last_name as photographer_name,
                       st.type_name, p.amount, p.payment_date, p.payment_method,
                       p.payment_status, p.transaction_id
                FROM payments p
                JOIN bookings b ON p.booking_id = b.booking_id
                JOIN clients c ON b.client_id = c.client_id
                JOIN photographers ph ON b.photographer_id = ph.photographer_id
                JOIN shoot_types st ON b.shoot_type_id = st.shoot_type_id
                ORDER BY p.payment_date DESC
            """)
            payments = cursor.fetchall()
            return render_template('manage_payments.html', payments=payments)
    except Exception as e:
        print(f"[Manage Payments Error] {e}")
        return render_template('manage_payments.html', payments=[])

@app.route('/manager/manage_shoot_types', methods=['GET', 'POST'])
@login_required
@role_required('manager')
def manage_shoot_types():
    """Manage shoot types"""
    if request.method == 'POST':
        try:
            with get_db_cursor() as cursor:
                type_name = request.form.get('type_name')
                base_price = float(request.form.get('base_price'))
                duration_hours = int(request.form.get('duration_hours'))
                description = request.form.get('description', '')
                
                if not all([type_name, base_price > 0, duration_hours > 0]):
                    flash('Invalid shoot type data.', 'danger')
                    return redirect(url_for('manage_shoot_types'))
                
                cursor.execute("""
                    INSERT INTO shoot_types (type_name, base_price, duration_hours, description)
                    VALUES (?, ?, ?, ?)
                """, (type_name, base_price, duration_hours, description))
                
                flash('Shoot type added successfully!', 'success')
                return redirect(url_for('manage_shoot_types'))
        except Exception as e:
            print(f"[Add Shoot Type Error] {e}")
            flash('Failed to add shoot type.', 'danger')
    
    try:
        with get_db_cursor() as cursor:
            cursor.execute("""
                SELECT shoot_type_id, type_name, base_price, duration_hours, description,
                       (SELECT COUNT(*) FROM bookings WHERE shoot_type_id = st.shoot_type_id) as booking_count
                FROM shoot_types st
                ORDER BY type_name
            """)
            shoot_types = cursor.fetchall()
            return render_template('manage_shoot_types.html', shoot_types=shoot_types)
    except Exception as e:
        print(f"[Manage Shoot Types Error] {e}")
        return render_template('manage_shoot_types.html', shoot_types=[])

# ============================================
# FEEDBACK & NOTIFICATION ROUTES
# ============================================
@app.route('/feedback/view_feedback')
@login_required
def view_feedback():
    """View all feedback"""
    try:
        with get_db_cursor() as cursor:
            cursor.execute("""
                SELECT f.feedback_id, f.rating, f.comment, f.response, f.created_at,
                       c.first_name + ' ' + c.last_name as client_name,
                       p.first_name + ' ' + p.last_name as photographer_name,
                       b.booking_id, b.shoot_date
                FROM feedback f
                JOIN clients c ON f.client_id = c.client_id
                JOIN photographers p ON f.photographer_id = p.photographer_id
                JOIN bookings b ON f.booking_id = b.booking_id
                ORDER BY f.created_at DESC
            """)
            feedbacks = cursor.fetchall()
            return render_template('view_feedback.html', feedbacks=feedbacks)
    except Exception as e:
        print(f"[View Feedback Error] {e}")
        return render_template('view_feedback.html', feedbacks=[])

@app.route('/feedback/view_all_feedback')
@login_required
def view_all_feedback():
    """Alias for view_feedback"""
    return redirect(url_for('view_feedback'))

@app.route('/notifications')
@login_required
def notifications():
    """View all notifications"""
    try:
        with get_db_cursor() as cursor:
            cursor.execute("""
                SELECT notification_id, message, notification_type, related_booking_id, is_read, created_at
                FROM notifications
                WHERE user_type = ? AND user_id = ?
                ORDER BY created_at DESC
            """, (session['role'].capitalize(), session['user_id']))
            notifications_list = cursor.fetchall()
            
            dashboard_route = f"{session['role']}_dashboard"
            return render_template('notifications.html',
                                 notifications=notifications_list,
                                 dashboard_route=dashboard_route)
    except Exception as e:
        print(f"[Notifications Error] {e}")
        return render_template('notifications.html', notifications=[])

@app.route('/all_notifications')
@login_required
def all_notifications():
    """Alias for notifications"""
    return redirect(url_for('notifications'))

@app.route('/notifications/mark_read/<int:notification_id>', methods=['POST'])
@login_required
def mark_notification_read(notification_id):
    """Mark notification as read"""
    try:
        with get_db_cursor() as cursor:
            cursor.execute("""
                UPDATE notifications 
                SET is_read = 1 
                WHERE notification_id = ? AND user_type = ? AND user_id = ?
            """, (notification_id, session['role'].capitalize(), session['user_id']))
            return {'success': True}
    except Exception as e:
        print(f"[Mark Read Error] {e}")
        return {'success': False}
@app.route('/notifications/mark_all_read', methods=['POST'])
@login_required
def mark_all_notifications_read():
    role = session.get('role')
    user_id = session.get('user_id')
    if not role or not user_id:
        flash('Session error. Please log in again.', 'danger')
        return redirect(url_for('login'))

    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'danger')
        return redirect(url_for('index'))

    try:
        cursor = conn.cursor()
        user_type_str = role.capitalize()  # Client / Photographer / Manager
        cursor.execute("UPDATE notifications SET is_read = 1 WHERE user_type = ? AND user_id = ?", (user_type_str, user_id))
        conn.commit()
        flash('All notifications marked as read.', 'success')
    except Exception as e:
        app.logger.exception("Error marking notifications read")
        flash(f'Failed to mark notifications as read: {str(e)}', 'danger')
    finally:
        try:
            cursor.close()
            conn.close()
        except:
            pass

    return redirect(url_for('notifications'))



# ============================================
# ERROR HANDLERS
# ============================================
@app.errorhandler(404)
def page_not_found(e):
    """Handle 404 errors"""
    return render_template('404.html'), 404

@app.errorhandler(500)
def internal_error(e):
    """Handle 500 errors"""
    return render_template('500.html'), 500

# ============================================
# RUN APPLICATION
# ============================================
if __name__ == '__main__':
    print("=" * 60)
    print("Photography Studio Management System - Starting")
    print("=" * 60)
    print(f"Database Server: {app.config['DB_SERVER']}")
    print(f"Database Name: {app.config['DB_NAME']}")
    print(f"ODBC Driver: {app.config['ODBC_DRIVER']}")
    print("=" * 60)
    print("Testing database connection...")
    
    # Test DB connection
    test_conn = get_db_connection()
    if test_conn:
        print("[SUCCESS] Database connection established!")
        test_conn.close()
    else:
        print("[WARNING] Could not connect to database")
    
    print("=" * 60)
    print("Starting Flask development server...")
    print("Access the application at: http://127.0.0.1:5000")
    print("=" * 60)
    
    app.run(debug=True, host='127.0.0.1', port=5000)
