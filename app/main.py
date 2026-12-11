"""Flask application entry point for QuantQuery."""

from flask import Flask, jsonify
from flask_cors import CORS

from api.v1.endpoints.admin import admin_bp
from api.v1.endpoints.chat import chat_bp
from core.telemetry import configure_langsmith


def create_app() -> Flask:
    configure_langsmith()
    app = Flask(__name__)
    CORS(app)

    app.register_blueprint(chat_bp)
    app.register_blueprint(admin_bp)

    @app.route("/health", methods=["GET"])
    def health():
        return jsonify({"status": "ok"}), 200

    return app


app = create_app()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000, debug=True)
