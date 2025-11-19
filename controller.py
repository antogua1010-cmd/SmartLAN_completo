import eventlet
eventlet.monkey_patch()
import os
import zipfile

from flask import Flask, render_template, send_from_directory, request
from flask import jsonify, send_file
from flask_socketio import SocketIO, emit
import json
import urllib.request
import threading

app = Flask(__name__)
socketio = SocketIO(
    app, 
    cors_allowed_origins="*", 
    async_mode='eventlet',
    ping_timeout=60,
    ping_interval=25,
    engineio_logger=False,
    socketio_logger=False
)

current_pin = None
host_connected = False
dashboard_sid = None
host_sid = None
host_ip = None  # IP del host para enviar comandos
host_sids = {}  # mapping ip -> sid para hosts que anuncian su presencia

@socketio.on('connect')
def handle_connect():
    try:
        client_ip = request.remote_addr
    except Exception:
        client_ip = 'unknown'
    print(f"[SocketIO] Cliente conectado desde {client_ip} (sid={getattr(request, 'sid', 'n/a')})")

@socketio.on('disconnect')
def handle_disconnect():
    print(f"[SocketIO] Cliente desconectado")

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/static/<path:filename>')
def serve_static(filename):
    return send_from_directory('static', filename)

@app.route('/host_page')
def host_page():
    return render_template('host_page.html')

@app.route('/download_agent')
def download_agent():
    # Usar ruta absoluta basada en la ubicación de este archivo
    base_dir = os.path.dirname(os.path.abspath(__file__))
    agent_dir = os.path.join(base_dir, 'agent_build')
    return send_from_directory(agent_dir, 'SmartLAN_Agent.exe', as_attachment=True)


@app.route('/download_agent_zip')
def download_agent_zip():
    # Crear un ZIP con el ejecutable y servirlo (reemplaza si ya existe)
    base_dir = os.path.dirname(os.path.abspath(__file__))
    agent_dir = os.path.join(base_dir, 'agent_build')
    exe_path = os.path.join(agent_dir, 'SmartLAN_Agent.exe')
    zip_path = os.path.join(agent_dir, 'SmartLAN_Agent.zip')

    # Asegurarse de que el ejecutable exista
    if not os.path.exists(exe_path):
        return "Agente no encontrado en el servidor.", 404

    # Crear ZIP (sobrescribe si existe)
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.write(exe_path, arcname='SmartLAN_Agent.exe')

    return send_from_directory(agent_dir, 'SmartLAN_Agent.zip', as_attachment=True)


@app.route('/download_agent_dist')
def download_agent_dist():
    # Servir el ejecutable generado dentro de agent/dist/agent.exe
    base_dir = os.path.dirname(os.path.abspath(__file__))
    # Ruta relativa hacia el folder ../agent/dist
    dist_dir = os.path.normpath(os.path.join(base_dir, '..', 'agent', 'dist'))
    exe_name = 'agent.exe'

    if not os.path.isdir(dist_dir):
        return "Directorio de dist del agente no encontrado en el servidor.", 404

    exe_path = os.path.join(dist_dir, exe_name)
    if not os.path.exists(exe_path):
        return "Ejecutable agent.exe no encontrado en agent/dist.", 404

    return send_from_directory(dist_dir, exe_name, as_attachment=True)


@app.route('/descagente')
def descagente():
    """Alias corto para descargar el agent.exe desde agent/dist (ruta: /descagente)."""
    base_dir = os.path.dirname(os.path.abspath(__file__))
    dist_dir = os.path.normpath(os.path.join(base_dir, '..', 'agent', 'dist'))
    exe_name = 'agent.exe'

    if not os.path.isdir(dist_dir):
        return "Directorio de dist del agente no encontrado en el servidor.", 404

    exe_path = os.path.join(dist_dir, exe_name)
    if not os.path.exists(exe_path):
        return "Ejecutable agent.exe no encontrado en agent/dist.", 404

    return send_from_directory(dist_dir, exe_name, as_attachment=True)

@app.route('/ingresar', methods=['GET'])
def ingresar():
    # Página donde el usuario en la PC cliente puede introducir el PIN para autorizar acceso
    return render_template('ingresar.html')

@app.route('/authorize_client', methods=['POST'])
def authorize_client():
    data = request.get_json() or {}
    pin = data.get('pin')
    client_ip = request.remote_addr
    app.logger.info(f"Authorize request from {client_ip} with PIN {pin}")

    # Emitir evento al dashboard indicando que este cliente (IP) solicita autorización
    socketio.emit('client_authorize_request', {'ip': client_ip, 'pin': pin}, namespace='/')
    return jsonify({'status': 'ok'})

@socketio.on('new_pin')
def handle_new_pin(data):
    global current_pin
    global dashboard_sid
    current_pin = data['pin']
    try:
        dashboard_sid = request.sid
    except Exception:
        dashboard_sid = None
    print(f"[Dashboard] Nuevo PIN generado: {current_pin}")

@socketio.on('host_connect')
def handle_host_connect(data):
    global host_connected
    global host_sid
    global current_pin
    global host_ip
    pin_entered = data.get('pin')
    # Obtener IP desde el payload o desde la conexión (request.remote_addr)
    ip = data.get('ip') or request.remote_addr
    try:
        host_sid = request.sid
    except Exception:
        host_sid = None
    
    print(f"[host_connect] Evento recibido desde {ip} (sid={host_sid})")
    print(f"[host_connect] PIN recibido: {pin_entered} (tipo: {type(pin_entered).__name__}), PIN esperado: {current_pin} (tipo: {type(current_pin).__name__})")
    
    # Convertir a strings para comparación
    pin_str = str(pin_entered).strip() if pin_entered else ''
    current_str = str(current_pin).strip() if current_pin else ''
    
    if pin_str == current_str and pin_str:
        host_ip = ip  # Guardar IP del host para enviar comandos
        print(f"[Dashboard] Host conectado correctamente desde IP {ip} (sid={host_sid})")
        host_connected = True
        # Notificar al dashboard (si está conectado)
        if dashboard_sid:
            socketio.emit('enable_controls', {}, room=dashboard_sid)
        else:
            socketio.emit('enable_controls', broadcast=True)
        # Pedir al host que inicie el stream
        if host_sid:
            socketio.emit('start_stream', {'message': 'start'}, room=host_sid)
    else:
        print(f"[Dashboard] PIN incorrecto ({pin_str} vs {current_str}) desde IP {ip}, host rechazado.")
        try:
            # informar al host si está conectado
            if host_sid:
                socketio.emit('host_rejected', {'reason': 'PIN incorrecto'}, room=host_sid)
        except Exception as e:
            print(f"[host_connect] Error emitiendo host_rejected: {e}")


# Cuando un host abre /ingresar y se conecta por Socket.IO, puede anunciarse
@socketio.on('host_announce')
def handle_host_announce(data):
    # Allow the host to provide its detected LAN IP in the payload (data['ip'])
    try:
        payload_ip = None
        if isinstance(data, dict):
            payload_ip = data.get('ip')
    except Exception:
        payload_ip = None

    try:
        client_ip = payload_ip or request.remote_addr
    except Exception:
        client_ip = payload_ip or 'unknown'
    print(f"[host_announce] Host visible desde {client_ip} (payload_ip={payload_ip})")
    # Guardar el sid para poder enviar eventos directos al host más tarde
    try:
        sid = request.sid
        if sid:
            host_sids[client_ip] = sid
            # también mantener referencia por SID por si hace falta
            host_sids[sid] = client_ip
    except Exception:
        pass

    # Notificar al dashboard para que muestre al host en la lista de pendientes
    try:
        socketio.emit('host_presence', {'ip': client_ip}, broadcast=True)
    except Exception as e:
        print(f"[host_announce] Error emitiendo host_presence: {e}")


@socketio.on('authorize_host')
def handle_authorize_host(data):
    """Evento enviado desde el dashboard: {ip, pin}.
    Buscamos el SID del host anunciado y le notificamos que fue autorizado.
    """
    try:
        ip = data.get('ip') if isinstance(data, dict) else None
        pin = data.get('pin') if isinstance(data, dict) else None
    except Exception:
        ip = None
        pin = None

    if not ip:
        print(f"[authorize_host] Llamada inválida sin IP: {data}")
        return

    sid = host_sids.get(ip)
    if not sid:
        # Intentar buscar IP similar (algunas redes devuelven 'unknown')
        print(f"[authorize_host] No se encontró SID para IP {ip}")
        socketio.emit('authorize_result', {'ip': ip, 'status': 'not_found'})
        return

    try:
        # Enviar evento al host concreto para que proceda (por ejemplo, iniciar flujo)
        socketio.emit('host_approved', {'pin': pin}, room=sid)
        print(f"[authorize_host] Host {ip} (sid={sid}) autorizado, enviado host_approved")
        socketio.emit('authorize_result', {'ip': ip, 'status': 'ok'})
    except Exception as e:
        print(f"[authorize_host] Error notificando al host {ip}: {e}")
        socketio.emit('authorize_result', {'ip': ip, 'status': 'error', 'error': str(e)})

@socketio.on('screen_update')
def handle_screen_update(data):
    # Log breve para depuración: tamaño del payload y emisión
    try:
        client_ip = request.remote_addr
    except Exception:
        client_ip = 'unknown'
    size = 0
    try:
        # Si envían base64 largo, medir la longitud
        if isinstance(data, str):
            size = len(data)
        elif isinstance(data, dict):
            # data puede venir como {'image': '...'} o similar
            for v in data.values():
                if isinstance(v, str):
                    size = max(size, len(v))
    except Exception:
        pass
    print(f"[SocketIO] screen_update recibido desde {client_ip}, payload ~{size} bytes")
    emit('update_screen', data, broadcast=True)

@socketio.on('mouse_move')
def handle_mouse_move(data):
    # Reenviar movimiento del mouse al navegador del host (control dentro del navegador)
    if host_connected and host_sid:
        try:
            socketio.emit('mouse_move', data, room=host_sid)
            x = data.get('x', 0)
            y = data.get('y', 0)
            print(f"[Control] Mouse_move reenviado al host (sid={host_sid}): ({x}, {y})")
        except Exception as e:
            print(f"[Control] Error reenviando mouse_move: {e}")

@socketio.on('mouse_click')
def handle_mouse_click(data):
    # Reenviar click al navegador del host (se simulará dentro de la página)
    if host_connected and host_sid:
        try:
            socketio.emit('mouse_click', data, room=host_sid)
            button = data.get('button', 'left')
            x = data.get('x')
            y = data.get('y')
            print(f"[Control] mouse_click reenviado al host (sid={host_sid}): {button} at ({x},{y})")
        except Exception as e:
            print(f"[Control] Error reenviando click: {e}")

@socketio.on('keyboard_input')
def handle_keyboard_input(data):
    # Reenviar entrada de teclado al navegador del host
    if host_connected and host_sid:
        try:
            socketio.emit('keyboard_input', data, room=host_sid)
            key = data.get('key', '')
            print(f"[Control] keyboard_input reenviado al host (sid={host_sid}): {key}")
        except Exception as e:
            print(f"[Control] Error reenviando keyboard_input: {e}")

if __name__ == "__main__":
    import socket as sock
    import logging
    
    # Logging
    logging.basicConfig(level=logging.INFO)
    
    # Obtener IP local
    try:
        s = sock.socket(sock.AF_INET, sock.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        local_ip = s.getsockname()[0]
        s.close()
    except:
        local_ip = "127.0.0.1"
    
    print(f"\n{'='*50}")
    print(f"SmartLAN Dashboard iniciado")
    print(f"URL Local: https://localhost:5000")
    print(f"URL Red: https://{local_ip}:5000")
    print(f"{'='*50}\n")
    
    # Intentar arrancar con TLS si existen los archivos del certificado
    base_dir = os.path.dirname(os.path.abspath(__file__))
    cert_path = os.path.join(base_dir, 'server.crt')
    key_path = os.path.join(base_dir, 'server.key')

    if os.path.exists(cert_path) and os.path.exists(key_path):
        try:
            # Usar Eventlet directamente para soportar TLS, envolviendo el socket
            import eventlet
            import eventlet.wsgi
            import socketio as socketio_lib

            print("Intentando iniciar servidor en HTTPS (SSL) usando 'server.crt' y 'server.key'")
            listener = eventlet.listen(("0.0.0.0", 5000))
            ssl_listener = eventlet.wrap_ssl(listener, certfile=cert_path, keyfile=key_path, server_side=True)

            # Construir el WSGI app que integra Socket.IO y Flask
            try:
                # socketio (instancia de Flask-SocketIO) expone el servidor subyacente
                # Usamos WSGIApp del paquete python-socketio para que maneje rutas /socket.io
                # y envolvemos con un middleware que inyecta 'flask.app' en environ para
                # que flask_socketio funcione correctamente bajo eventlet.wsgi.server.
                try:
                    from socketio import WSGIApp as SocketIOWSGIApp
                except Exception:
                    SocketIOWSGIApp = socketio_lib.WSGIApp

                # El primer argumento es el servidor subyacente (socketio.server)
                inner_app = SocketIOWSGIApp(socketio.server, app.wsgi_app)

                # Middleware que asegura que 'flask.app' esté presente en environ
                class InjectFlaskAppMiddleware:
                    def __init__(self, inner):
                        self.inner = inner
                    def __call__(self, environ, start_response):
                        try:
                            environ['flask.app'] = app
                        except Exception:
                            pass
                        return self.inner(environ, start_response)

                wsgi_app = InjectFlaskAppMiddleware(inner_app)

            except Exception as e:
                print(f"Error construyendo WSGI app Socket.IO: {e}")
                raise

            print(f"Servidor iniciado en modo HTTPS en https://{local_ip}:5000 (autofirmado)")
            eventlet.wsgi.server(ssl_listener, wsgi_app)
            raise SystemExit(0)
        except OSError as e:
            print(f"Error al bindear el puerto (probablemente en uso): {e}")
            print("Asegúrate de que ningún otro proceso esté usando el puerto 5000 o cambia el puerto en el código.")
            raise
        except Exception as e:
            print(f"Error iniciando en HTTPS: {e}")
            print("Cayendo a HTTP (sin SSL)")

    # No hay fallback a HTTP: si no se puede arrancar en HTTPS, salir y pedir acción manual
    print("El servidor está configurado para HTTPS únicamente. Si no puedes acceder, revisa el certificado autofirmado en el navegador.")
    print("Para aceptar el certificado en Brave/Chrome: visita https://{0}:5000 y acepta el riesgo/añade excepción.").format(local_ip)
    raise SystemExit(0)

