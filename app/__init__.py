from dotenv import load_dotenv
from flask import Flask, jsonify

from .config import Config
from .extensions import csrf, db, login_manager, migrate


def create_app(config_class=Config) -> Flask:
    load_dotenv()
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)

    @app.get("/health")
    def health():
        return jsonify({"status": "ok"})

    return app