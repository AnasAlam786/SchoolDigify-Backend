
from src import create_app, initialize_mqtt

app = create_app()

initialize_mqtt(app)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
