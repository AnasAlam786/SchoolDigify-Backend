def post_worker_init(worker):
    from app import app
    from src import initialize_mqtt

    initialize_mqtt(app)