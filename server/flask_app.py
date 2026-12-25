import asyncio
import json
import logging
import os
import pathlib
import queue
import tempfile
import threading

import flask
from flask_cors import CORS
from werkzeug.utils import secure_filename

from factlabel import Service
from website import Website


MAX_UPLOAD_BYTES = 50 * 2**20
KEEP_ALIVE_SECONDS = 1.0
LOGGER = logging.getLogger(__name__)

routes = flask.Blueprint('routes', __name__)


def create_app(kind: str) -> flask.Flask:
    """The web application of a kind of model, that has its website in web/<kind>."""
    website = Website(kind)
    application = flask.Flask(__name__, static_folder=None)
    application.config['MAX_CONTENT_LENGTH'] = MAX_UPLOAD_BYTES
    application.extensions['service'] = website.service()
    application.extensions['website'] = website
    application.register_blueprint(routes)
    CORS(application)
    return application


def current_service() -> Service:
    return flask.current_app.extensions['service']


@routes.route('/', methods=['GET'])
def index():
    return flask.current_app.extensions['website'].index()


@routes.route('/static/<path:path>', methods=['GET'])
def static(path):
    return flask.send_from_directory(
        flask.current_app.extensions['website'].static_folder(path), path)


@routes.route('/', methods=['POST'])
def upload_model():
    model_file = flask.request.files.get('inputModel')
    if not model_file or not model_file.filename:
        return flask.jsonify({'error': 'Model not provided.'}), 400
    # The request is not available in the thread that does the work.
    content = model_file.read()
    filename = model_file.filename
    form = flask.request.form.to_dict()
    light_fact_label = 'lightFactLabel' in form
    service = current_service()

    async def characterize(on_progress):
        # The name comes from the client: it must not choose the folder, and two users may
        # upload files with the same name at the same time.
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder) / (secure_filename(filename) or 'model')
            path.write_bytes(content)
            return await service.characterize_file(str(path), form, light_fact_label, on_progress)

    return stream(characterize)


@routes.route('/uploadJSON', methods=['POST'])
def upload_json():
    json_file = flask.request.files.get('inputCharacterization')
    if not json_file:
        return flask.jsonify({'error': 'Characterization not provided.'}), 400
    content = json_file.read()
    service = current_service()

    async def load(on_progress):
        on_progress(20, "Reading JSON file...")
        return service.load_characterization(json.loads(content))

    return stream(load)


@routes.route('/fromURL', methods=['POST'])
def from_url():
    url = (flask.request.get_json(silent=True) or {}).get('url')
    if not url:
        return flask.jsonify({'error': 'URL not provided.'}), 400
    service = current_service()
    return stream(lambda on_progress: service.characterize_url(url, on_progress))


def stream(task):
    """Run ``task(on_progress)`` in a thread and send its progress and its result as
    server-sent events.

    The task is cancelled when the client closes the connection, because the user cancelled it
    or left the page. That is only noticed when something is sent, so there is always something."""
    events = queue.Queue()
    closed = threading.Event()

    def on_progress(percentage, message, detail=None):
        events.put({'type': 'progress', 'p': percentage, 'm': str(message), 'd': str(detail or '')})

    async def run():
        running = asyncio.ensure_future(task(on_progress))
        while not (await asyncio.wait({running}, timeout=0.25))[0]:
            if closed.is_set():
                running.cancel()
        return running.result()

    def work():
        try:
            events.put({'type': 'final', 'data': asyncio.run(run())})
        except asyncio.CancelledError:
            LOGGER.info('The client closed the connection: the analysis is cancelled')
        except Exception as error:
            LOGGER.exception('The fact label could not be generated')
            events.put({'type': 'error', 'msg': str(error)})
        finally:
            events.put(None)

    threading.Thread(target=work, daemon=True).start()

    def generate():
        while True:
            try:
                event = events.get(timeout=KEEP_ALIVE_SECONDS)
            except queue.Empty:
                yield ': working\n\n'  # a comment, that the client ignores
                continue
            if event is None:
                return
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    # Without X-Accel-Buffering, nginx keeps the events until the end.
    response = flask.Response(generate(), mimetype='text/event-stream',
                              headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})
    response.call_on_close(closed.set)
    return response


# Each website is a different application: FACTLABEL_KIND=uml gunicorn flask_app:app
app = create_app(os.environ.get('FACTLABEL_KIND', 'fm'))


if __name__ == '__main__':
    # For development. In production: gunicorn (see the deployment guide). The debugger lets anyone who
    # reaches the server run code in it, so it has to be asked for and only listens locally.
    logging.basicConfig(level=logging.INFO)
    debug = os.environ.get('FLASK_DEBUG') == '1'
    app.run(host='127.0.0.1' if debug else os.environ.get('HOST', '127.0.0.1'),
            port=int(os.environ.get('PORT', '5000')), debug=debug)
