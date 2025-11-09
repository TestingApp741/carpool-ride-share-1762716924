import logging
from flask import Blueprint, request, jsonify, current_app
from werkzeug.security import check_password_hash
from backend.auth import AuthService
from backend.auth import profile as profile_interface

auth_bp = Blueprint('auth', __name__, url_prefix='/auth')
logger = logging.getLogger(__name__)

auth_service = AuthService.get_instance()


def _validate_registration_data(data):
    required_fields = ['username', 'email', 'password']
    errors = []
    for field in required_fields:
        if field not in data or not isinstance(data[field], str) or not data[field].strip():
            errors.append(f"Missing or invalid field: {field}")
    if errors:
        return False, errors
    return True, None


def _validate_login_data(data):
    required_fields = ['username', 'password']
    errors = []
    for field in required_fields:
        if field not in data or not isinstance(data[field], str) or not data[field].strip():
            errors.append(f"Missing or invalid field: {field}")
    if errors:
        return False, errors
    return True, None


def _validate_profile_update_data(data):
    allowed_fields = {'email', 'display_name', 'phone', 'avatar_url'}
    if not isinstance(data, dict):
        return False, ["Invalid data format"]
    invalid_fields = [k for k in data.keys() if k not in allowed_fields]
    if invalid_fields:
        return False, [f"Invalid field(s) for update: {', '.join(invalid_fields)}"]
    return True, None


@auth_bp.route('/register', methods=['POST'])
def register():
    try:
        data = request.get_json(force=True)
    except Exception as e:
        logger.warning(f"Invalid JSON in registration request: {e}")
        return jsonify({"error": "Invalid JSON data"}), 400

    valid, errors = _validate_registration_data(data)
    if not valid:
        return jsonify({"errors": errors}), 400

    try:
        user = auth_service.register_user(
            username=data['username'].strip(),
            email=data['email'].strip(),
            password=data['password']
        )
        return jsonify({"message": "User registered successfully", "user_id": user.id}), 201
    except auth_service.UserAlreadyExistsError as e:
        logger.info(f"Registration attempt with existing user: {data['username']}")
        return jsonify({"error": "User already exists"}), 409
    except Exception as e:
        logger.error(f"Unexpected error during registration: {e}", exc_info=True)
        return jsonify({"error": "Internal server error"}), 500


@auth_bp.route('/login', methods=['POST'])
def login():
    try:
        data = request.get_json(force=True)
    except Exception as e:
        logger.warning(f"Invalid JSON in login request: {e}")
        return jsonify({"error": "Invalid JSON data"}), 400

    valid, errors = _validate_login_data(data)
    if not valid:
        return jsonify({"errors": errors}), 400

    try:
        user = auth_service.authenticate_user(
            username=data['username'].strip(),
            password=data['password']
        )
        if not user:
            logger.info(f"Failed login attempt for username: {data['username']}")
            return jsonify({"error": "Invalid username or password"}), 401

        access_token = auth_service.generate_access_token(user.id)
        refresh_token = auth_service.generate_refresh_token(user.id)

        response = jsonify({
            "message": "Login successful",
            "access_token": access_token,
            "refresh_token": refresh_token,
            "user": {
                "id": user.id,
                "username": user.username,
                "email": user.email,
                "display_name": user.display_name,
                "avatar_url": user.avatar_url
            }
        })
        # Set HttpOnly cookies for refresh token if desired
        # response.set_cookie('refresh_token', refresh_token, httponly=True, secure=True, samesite='Lax')
        return response, 200
    except Exception as e:
        logger.error(f"Unexpected error during login: {e}", exc_info=True)
        return jsonify({"error": "Internal server error"}), 500


@auth_bp.route('/logout', methods=['POST'])
def logout():
    auth_header = request.headers.get('Authorization', '')
    token = None
    if auth_header.startswith('Bearer '):
        token = auth_header[len('Bearer '):].strip()

    if not token:
        return jsonify({"error": "Authorization token required"}), 401

    try:
        auth_service.invalidate_token(token)
        return jsonify({"message": "Logout successful"}), 200
    except auth_service.TokenInvalidError:
        return jsonify({"error": "Invalid or expired token"}), 401
    except Exception as e:
        logger.error(f"Unexpected error during logout: {e}", exc_info=True)
        return jsonify({"error": "Internal server error"}), 500


@auth_bp.route('/token/refresh', methods=['POST'])
def refresh_token():
    try:
        data = request.get_json(force=True)
    except Exception as e:
        logger.warning(f"Invalid JSON in token refresh request: {e}")
        return jsonify({"error": "Invalid JSON data"}), 400

    refresh_token = data.get('refresh_token')
    if not refresh_token or not isinstance(refresh_token, str):
        return jsonify({"error": "Refresh token is required"}), 400

    try:
        user_id = auth_service.validate_refresh_token(refresh_token)
        if not user_id:
            return jsonify({"error": "Invalid or expired refresh token"}), 401

        new_access_token = auth_service.generate_access_token(user_id)
        new_refresh_token = auth_service.generate_refresh_token(user_id)

        return jsonify({
            "access_token": new_access_token,
            "refresh_token": new_refresh_token
        }), 200
    except Exception as e:
        logger.error(f"Unexpected error during token refresh: {e}", exc_info=True)
        return jsonify({"error": "Internal server error"}), 500


@auth_bp.route('/profile', methods=['GET'])
def get_profile():
    auth_header = request.headers.get('Authorization', '')
    token = None
    if auth_header.startswith('Bearer '):
        token = auth_header[len('Bearer '):].strip()

    if not token:
        return jsonify({"error": "Authorization token required"}), 401

    try:
        user_id = auth_service.validate_access_token(token)
        if not user_id:
            return jsonify({"error": "Invalid or expired token"}), 401

        user_profile = profile_interface(user_id)
        if not user_profile:
            return jsonify({"error": "User profile not found"}), 404

        # Exclude sensitive fields
        safe_profile = {
            "id": user_profile.id,
            "username": user_profile.username,
            "email": user_profile.email,
            "display_name": user_profile.display_name,
            "phone": user_profile.phone,
            "avatar_url": user_profile.avatar_url,
            "created_at": user_profile.created_at.isoformat() if user_profile.created_at else None,
            "updated_at": user_profile.updated_at.isoformat() if user_profile.updated_at else None,
        }
        return jsonify(safe_profile), 200
    except Exception as e:
        logger.error(f"Unexpected error fetching profile: {e}", exc_info=True)
        return jsonify({"error": "Internal server error"}), 500


@auth_bp.route('/profile', methods=['PUT'])
def update_profile():
    auth_header = request.headers.get('Authorization', '')
    token = None
    if auth_header.startswith('Bearer '):
        token = auth_header[len('Bearer '):].strip()

    if not token:
        return jsonify({"error": "Authorization token required"}), 401

    try:
        user_id = auth_service.validate_access_token(token)
        if not user_id:
            return jsonify({"error": "Invalid or expired token"}), 401
    except Exception as e:
        logger.error(f"Token validation error during profile update: {e}", exc_info=True)
        return jsonify({"error": "Invalid or expired token"}), 401

    try:
        data = request.get_json(force=True)
    except Exception as e:
        logger.warning(f"Invalid JSON in profile update request: {e}")
        return jsonify({"error": "Invalid JSON data"}), 400

    valid, errors = _validate_profile_update_data(data)
    if not valid:
        return jsonify({"errors": errors}), 400

    try:
        updated_profile = auth_service.update_user_profile(user_id, data)
        if not updated_profile:
            return jsonify({"error": "User profile not found"}), 404

        safe_profile = {
            "id": updated_profile.id,
            "username": updated_profile.username,
            "email": updated_profile.email,
            "display_name": updated_profile.display_name,
            "phone": updated_profile.phone,
            "avatar_url": updated_profile.avatar_url,
            "created_at": updated_profile.created_at.isoformat() if updated_profile.created_at else None,
            "updated_at": updated_profile.updated_at.isoformat() if updated_profile.updated_at else None,
        }
        return jsonify({"message": "Profile updated successfully", "profile": safe_profile}), 200
    except auth_service.ProfileUpdateConflictError:
        return jsonify({"error": "Profile update conflict, please retry"}), 409
    except Exception as e:
        logger.error(f"Unexpected error during profile update: {e}", exc_info=True)
        return jsonify({"error": "Internal server error"}), 500