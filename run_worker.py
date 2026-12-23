import time
from app import create_app


def main() -> None:
    app = create_app()
    with app.app_context():
        print("Outbox worker scaffold started (MAIL_PROVIDER =", app.config["MAIL_PROVIDER"], ")")
        while True:
            time.sleep(60)


if __name__ == "__main__":
    main()