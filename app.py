from flask import Flask, jsonify, send_from_directory, request
from pathlib import Path
import os
import sys
import argparse
import socket
import logging

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

app = Flask(__name__)

# Configure JSON responses for consistent formatting
app.config['JSONIFY_PRETTYPRINT_REGULAR'] = True
app.config['JSON_SORT_KEYS'] = False

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger(__name__)


@app.route('/')
def serve_smoke_test():
    """
    Serve the smoke-test HTML page to verify UI rendering without static folder dependencies.
    """
    base_dir = Path(__file__).resolve().parent
    filename = 'test_index.html'
    file_path = base_dir / filename
    if not file_path.is_file():
        logger.error(f"Smoke test HTML file not found: {file_path}")
        return "Smoke test page not found.", 404
    return send_from_directory(base_dir, filename)


@app.route('/api/health', methods=['GET'])
def health_check():
    """
    Health check endpoint for automated monitoring.
    Returns JSON status.
    """
    return jsonify({"status": "ok"}), 200


def find_free_port():
    """
    Find a free port on localhost by binding to port 0.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('', 0))
        return s.getsockname()[1]


def parse_cli_args():
    """
    Parse command line arguments for host and port.
    """
    parser = argparse.ArgumentParser(description="Run the Carpool Mobile Backend Flask Server")
    parser.add_argument('--host', type=str, default='0.0.0.0', help='Host to listen on (default: 0.0.0.0)')
    parser.add_argument('--port', type=int, help='Port to listen on (default: env PREVIEW_SERVER_PORT or PORT or random free port)')
    args = parser.parse_args()
    return args.host, args.port


if __name__ == "__main__":
    host, port = parse_cli_args()

    # Environment variable overrides
    env_port = os.getenv('PREVIEW_SERVER_PORT') or os.getenv('PORT')
    if port is None:
        if env_port and env_port.isdigit():
            port = int(env_port)
            logger.info(f"Using port from environment variable: {port}")
        else:
            port = find_free_port()
            logger.info(f"No port specified, using random free port: {port}")
    else:
        logger.info(f"Using port from CLI argument: {port}")

    logger.info(f"Starting Flask app on {host}:{port} (debug=False)")
    try:
        app.run(host=host, port=port, debug=False)
    except Exception as e:
        logger.exception(f"Failed to start Flask server: {e}")
        sys.exit(1)