import os
import sys
import json
import threading
import subprocess
from collections import deque
from flask import Flask, render_template, request, jsonify

app = Flask(__name__)
CONFIG_FILE = "config.json"
bot_process = None
log_buffer = deque(maxlen=500)

def read_process_output(proc):
    global log_buffer
    for line in iter(proc.stdout.readline, b''):
        try:
            log_buffer.append(line.decode('utf-8', errors='replace').strip())
        except:
            pass

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/config', methods=['GET', 'POST'])
def handle_config():
    if request.method == 'POST':
        try:
            with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
                json.dump(request.json, f, indent=2, ensure_ascii=False)
            return jsonify({"status": "success"})
        except Exception as e:
            return jsonify({"status": "error", "message": str(e)}), 400
    else:
        if os.path.exists(CONFIG_FILE):
             with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                 return jsonify(json.load(f))
        return jsonify({})

@app.route('/api/status', methods=['GET'])
def get_status():
    global bot_process
    is_running = bot_process is not None and bot_process.poll() is None
    return jsonify({"running": is_running})

@app.route('/api/logs', methods=['GET'])
def get_logs():
    return jsonify({"logs": list(log_buffer)})

@app.route('/api/action', methods=['POST'])
def handle_action():
    global bot_process
    action = request.json.get('action')
    if action == 'start':
        if bot_process is None or bot_process.poll() is not None:
            bot_process = subprocess.Popen(
                [sys.executable, "sy.py"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                bufsize=1
            )
            t = threading.Thread(target=read_process_output, args=(bot_process,))
            t.daemon = True
            t.start()
            return jsonify({"status": "started"})
        return jsonify({"status": "already_running"}), 400
    elif action == 'stop':
        if bot_process and bot_process.poll() is None:
            bot_process.terminate()
            bot_process.wait()
            return jsonify({"status": "stopped"})
        return jsonify({"status": "not_running"}), 400
    return jsonify({"status": "invalid_action"}), 400

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 8080))
    app.run(host='0.0.0.0', port=port, debug=False)
