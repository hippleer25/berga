import logging
import bcrypt
from database.init_db import get_db
from auth.token import create_token

logger = logging.getLogger(__name__)


def user_register(x_user_data):
    username = x_user_data.username
    if not username or not username.strip():
        return {"status": "error", "code": "missing_fields", "message": "Username is required"}
    username = username.strip()
    if len(username) < 2 or len(username) > 50:
        return {"status": "error", "code": "invalid_username", "message": "Username must be between 2 and 50 characters"}
    if not x_user_data.password or len(x_user_data.password) < 6:
        return {"status": "error", "code": "invalid_password", "message": "Password must be at least 6 characters"}
    if len(x_user_data.password.encode("utf-8")) > 72:
        return {"status": "error", "code": "invalid_password", "message": "Password must be at most 72 bytes"}
    email = (x_user_data.email or "").strip() or None
    full_name = (x_user_data.full_name or "").strip() or None
    logger.info("Registering user: %s", username)
    try:
        password_hash = bcrypt.hashpw(
            x_user_data.password.encode("utf-8"), bcrypt.gensalt()
        ).decode("utf-8")

        with get_db() as conn:
            cursor = conn.cursor()
            try:
                # Explicit pre-checks so "taken" errors surface as clear codes
                # instead of relying on parsing the MySQL duplicate-key message.
                cursor.execute(
                    "SELECT username FROM users WHERE username = %s LIMIT 1", (username,)
                )
                if cursor.fetchone():
                    return {"status": "error", "code": "username_taken", "message": "Username already taken"}
                if email:
                    cursor.execute(
                        "SELECT id FROM users WHERE email = %s LIMIT 1", (email,)
                    )
                    if cursor.fetchone():
                        return {"status": "error", "code": "email_taken", "message": "Email already taken"}

                sql = "INSERT INTO users (username, password_hash, email, full_name) VALUES (%s, %s, %s, %s)"
                val = (username, password_hash, email, full_name)
                cursor.execute(sql, val)
                conn.commit()
                count = cursor.rowcount
                token = create_token(username)
                return {
                    "status": "success",
                    "message": f"{count} user registered successfully!",
                    "access_token": token,
                    "token_type": "bearer"
                }
            except Exception as e:
                conn.rollback()
                err_msg = str(e)
                if "Duplicate entry" in err_msg or "UNIQUE" in err_msg.upper():
                    if "email" in err_msg.lower():
                        return {"status": "error", "code": "email_taken", "message": "Email already taken"}
                    return {"status": "error", "code": "username_taken", "message": "Username already taken"}
                logger.error("Registration error: %s", e)
                return {"status": "error", "code": "server_error", "message": "Registration failed. Please try again."}
            finally:
                cursor.close()
    except Exception as e:
        logger.error("Registration error: %s", e)
        return {"status": "error", "code": "server_error", "message": "Registration failed. Please try again."}
