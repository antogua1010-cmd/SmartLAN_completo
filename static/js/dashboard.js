// Configurar la conexión WebSocket correctamente
var socketURL = location.protocol + '//' + location.hostname + ':' + (location.port || (location.protocol === 'https:' ? 443 : 80));

console.log('Conectando a:', socketURL);

var socket = io.connect(socketURL, {
    reconnection: true,
    reconnectionDelay: 1000,
    reconnectionDelayMax: 5000,
    reconnectionAttempts: 10,
    transports: ['websocket', 'polling']
});

socket.on('connect', () => {
    console.log('Conectado al servidor');
    document.getElementById('status').textContent = 'Conectado al servidor';
});

socket.on('disconnect', () => {
    console.log('Desconectado del servidor');
    document.getElementById('status').textContent = 'Desconectado del servidor';
});

socket.on('connect_error', (error) => {
    console.error('Error de conexión:', error);
    document.getElementById('status').textContent = 'Error de conexión: ' + error;
});

// Mantenimiento y renderizado de hosts detectados en la LAN
let hosts = {}; // { ip: timestamp }

socket.on('host_presence', (data) => {
    try {
        const ip = (data && data.ip) ? data.ip : data;
        if (!ip) return;
        hosts[ip] = Date.now();
        renderHostsList();
    } catch (e) {
        console.warn('host_presence error', e);
    }
});

function renderHostsList() {
    const ul = document.getElementById('hostsList');
    if (!ul) return;
    ul.innerHTML = '';
    Object.keys(hosts).forEach(ip => {
        const li = document.createElement('li');
        li.style.padding = '6px 8px';
        li.style.borderBottom = '1px solid #eee';

        const span = document.createElement('span');
        span.textContent = ip;
        span.style.marginRight = '12px';

        const btn = document.createElement('button');
        btn.textContent = 'Autorizar';
        btn.style.padding = '6px 10px';
        btn.style.marginLeft = '8px';
        btn.onclick = () => {
            const currentPin = document.getElementById('pinDisplay').textContent || '';
            statusP.textContent = `Autorizando ${ip}...`;
            socket.emit('authorize_host', {ip: ip, pin: currentPin});
        };

        li.appendChild(span);
        li.appendChild(btn);
        ul.appendChild(li);
    });
}

// Limpiar hosts antiguos cada 15 segundos (timeout de 30s)
setInterval(() => {
    const now = Date.now();
    let changed = false;
    Object.keys(hosts).forEach(ip => {
        if (now - hosts[ip] > 30000) {
            delete hosts[ip];
            changed = true;
        }
    });
    if (changed) renderHostsList();
}, 15000);

const pinDisplay = document.getElementById('pinDisplay');
const generatePinBtn = document.getElementById('generatePin');
const viewScreenBtn = document.getElementById('viewScreen');
const controlHostBtn = document.getElementById('controlHost');
const extendSessionBtn = document.getElementById('extendSession');
const revokeAccessBtn = document.getElementById('revokeAccess');
const statusP = document.getElementById('status');

statusP.textContent = 'Inicializando conexión...';
console.log('Página cargada, intentando conectar...');
const timerP = document.getElementById('timer');
const canvas = document.getElementById('remoteScreen');
const ctx = canvas.getContext('2d');
const fullscreenBtn = document.getElementById('fullscreenBtn');

let sessionTime = 1800; // 30 minutos
let isControlling = false;
let isFullscreen = false;

generatePinBtn.onclick = () => {
    let pin = Math.floor(100000 + Math.random() * 900000);
    pinDisplay.textContent = pin;
    socket.emit('new_pin', {pin: pin});
}

socket.on('enable_controls', () => {
    viewScreenBtn.disabled = false;
    controlHostBtn.disabled = false;
    extendSessionBtn.disabled = false;
    revokeAccessBtn.disabled = false;
    statusP.textContent = "Host conectado!";
    fullscreenBtn.style.display = 'block';  // Mostrar botón de pantalla completa
});

socket.on('update_screen', (data) => {
    let img = new Image();
    img.src = 'data:image/png;base64,' + data;
    img.onload = () => {
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    }
});

// Evento: un cliente en la LAN ha enviado su PIN desde la página /ingresar
socket.on('client_authorize_request', (payload) => {
    console.log('Solicitud de autorización desde cliente:', payload);
    // Mostrar en la interfaz (puedes adaptar esto para crear una lista de solicitudes)
    statusP.textContent = `Solicitud de ${payload.ip} con PIN ${payload.pin}`;
    // Auto habilitar controles si el PIN coincide con el mostrado actualmente
    try{
        const currentPin = parseInt(document.getElementById('pinDisplay').textContent);
        if(currentPin && parseInt(payload.pin) === currentPin){
            statusP.textContent = `PIN correcto. Host ${payload.ip} autorizado.`;
            socket.emit('authorize_host', {ip: payload.ip});
        }
    }catch(e){ console.warn('No se pudo comparar PIN', e) }
});

controlHostBtn.onclick = () => {
    isControlling = !isControlling;
    controlHostBtn.textContent = isControlling ? "Detener Control" : "Controlar Host";
    if (isControlling) {
        canvas.style.cursor = 'crosshair';
        statusP.textContent = "Control remoto ACTIVO";
    } else {
        canvas.style.cursor = 'default';
        statusP.textContent = "Control remoto desactivado";
    }
}

canvas.addEventListener('mousemove', (e) => {
    if (!isControlling) return;
    let rect = canvas.getBoundingClientRect();
    let x = Math.floor((e.clientX - rect.left) * (1920 / canvas.width));
    let y = Math.floor((e.clientY - rect.top) * (1080 / canvas.height));
    socket.emit('mouse_move', {x: x, y: y});
});

canvas.addEventListener('mousedown', (e) => {
    if (!isControlling) return;
    let button = 'left';
    if (e.button === 2) button = 'right';
    if (e.button === 1) button = 'middle';
    let rect = canvas.getBoundingClientRect();
    let x = Math.floor((e.clientX - rect.left) * (1920 / canvas.width));
    let y = Math.floor((e.clientY - rect.top) * (1080 / canvas.height));
    socket.emit('mouse_click', {button: button, action: 'down', x: x, y: y});
    e.preventDefault();
});

canvas.addEventListener('mouseup', (e) => {
    if (!isControlling) return;
    let button = 'left';
    if (e.button === 2) button = 'right';
    if (e.button === 1) button = 'middle';
    let rect = canvas.getBoundingClientRect();
    let x = Math.floor((e.clientX - rect.left) * (1920 / canvas.width));
    let y = Math.floor((e.clientY - rect.top) * (1080 / canvas.height));
    socket.emit('mouse_click', {button: button, action: 'up', x: x, y: y});
});

canvas.addEventListener('dblclick', (e) => {
    if (!isControlling) return;
    let rect = canvas.getBoundingClientRect();
    let x = Math.floor((e.clientX - rect.left) * (1920 / canvas.width));
    let y = Math.floor((e.clientY - rect.top) * (1080 / canvas.height));
    socket.emit('mouse_click', {button: 'left', action: 'double', x: x, y: y});
});

canvas.addEventListener('contextmenu', (e) => {
    if (!isControlling) return;
    e.preventDefault();
});

document.addEventListener('keydown', (e) => {
    if (!isControlling) return;
    // Evitar combinaciones de teclado del navegador
    if ((e.ctrlKey || e.metaKey) && (e.key === 'w' || e.key === 'q')) return;
    socket.emit('keyboard_input', {key: e.key, code: e.code, action: 'down'});
});

document.addEventListener('keyup', (e) => {
    if (!isControlling) return;
    socket.emit('keyboard_input', {key: e.key, code: e.code, action: 'up'});
});

// Botón de pantalla completa
fullscreenBtn.addEventListener('click', () => {
    if (!isFullscreen) {
        // Entrar en pantalla completa
        if (canvas.requestFullscreen) {
            canvas.requestFullscreen();
        } else if (canvas.webkitRequestFullscreen) {
            canvas.webkitRequestFullscreen();
        } else if (canvas.mozRequestFullScreen) {
            canvas.mozRequestFullScreen();
        } else if (canvas.msRequestFullscreen) {
            canvas.msRequestFullscreen();
        }
        isFullscreen = true;
        fullscreenBtn.textContent = 'Salir de Pantalla Completa';
    } else {
        // Salir de pantalla completa
        if (document.exitFullscreen) {
            document.exitFullscreen();
        } else if (document.webkitExitFullscreen) {
            document.webkitExitFullscreen();
        } else if (document.mozCancelFullScreen) {
            document.mozCancelFullScreen();
        } else if (document.msExitFullscreen) {
            document.msExitFullscreen();
        }
        isFullscreen = false;
        fullscreenBtn.textContent = 'Pantalla Completa';
    }
});

// Detectar cambios de fullscreen
document.addEventListener('fullscreenchange', () => {
    if (!document.fullscreenElement) {
        isFullscreen = false;
        fullscreenBtn.textContent = 'Pantalla Completa';
    }
});

document.addEventListener('webkitfullscreenchange', () => {
    if (!document.webkitFullscreenElement) {
        isFullscreen = false;
        fullscreenBtn.textContent = 'Pantalla Completa';
    }
});

function startTimer() {
    let interval = setInterval(() => {
        if(sessionTime <= 0){
            clearInterval(interval);
            statusP.textContent = "Sesión finalizada";
            viewScreenBtn.disabled = true;
            controlHostBtn.disabled = true;
            extendSessionBtn.disabled = true;
            revokeAccessBtn.disabled = true;
            return;
        }
        let min = Math.floor(sessionTime / 60);
        let sec = sessionTime % 60;
        timerP.textContent = `Tiempo restante: 00:${min.toString().padStart(2,'0')}:${sec.toString().padStart(2,'0')}`;
        sessionTime--;
    }, 1000);
}

startTimer();
