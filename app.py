import json
import os
import secrets
import sqlite3
import hashlib
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).parent
PUBLIC = ROOT / 'public'
DB_PATH = ROOT / 'family.db'


def db_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = db_conn()
    cur = conn.cursor()
    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          email TEXT UNIQUE NOT NULL,
          password_hash TEXT NOT NULL,
          salt TEXT NOT NULL,
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS sessions (
          token TEXT PRIMARY KEY,
          user_id INTEGER NOT NULL,
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS persons (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER NOT NULL,
          full_name TEXT NOT NULL,
          birth_date TEXT,
          photo_url TEXT,
          gender TEXT,
          notes TEXT,
          x REAL DEFAULT 80,
          y REAL DEFAULT 80
        );
        CREATE TABLE IF NOT EXISTS relations (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER NOT NULL,
          from_person_id INTEGER NOT NULL,
          to_person_id INTEGER NOT NULL,
          relation_type TEXT NOT NULL
        );
        """
    )
    conn.commit()
    conn.close()


def hash_password(password, salt):
    return hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), 120000).hex()


class Handler(BaseHTTPRequestHandler):
    def _send_json(self, payload, status=200, set_cookie=None):
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        if set_cookie:
            self.send_header('Set-Cookie', set_cookie)
        self.end_headers()
        self.wfile.write(data)

    def _parse_json(self):
        length = int(self.headers.get('Content-Length', '0'))
        if length == 0:
            return {}
        return json.loads(self.rfile.read(length).decode())

    def _session_user(self):
        cookie_header = self.headers.get('Cookie', '')
        cookies = SimpleCookie(cookie_header)
        token = cookies.get('session_token')
        if not token:
            return None
        conn = db_conn()
        row = conn.execute(
            'SELECT users.id, users.email FROM sessions JOIN users ON users.id = sessions.user_id WHERE sessions.token = ?',
            (token.value,),
        ).fetchone()
        conn.close()
        return dict(row) if row else None

    def _serve_static(self, rel_path='index.html'):
        file_path = PUBLIC / rel_path
        if not file_path.exists() or not file_path.is_file():
            self.send_error(404)
            return
        ctype = 'text/plain'
        if file_path.suffix == '.html':
            ctype = 'text/html; charset=utf-8'
        elif file_path.suffix == '.css':
            ctype = 'text/css; charset=utf-8'
        elif file_path.suffix == '.js':
            ctype = 'application/javascript; charset=utf-8'
        data = file_path.read_bytes()
        self.send_response(200)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == '/api/auth/me':
            user = self._session_user()
            self._send_json({'user': user})
            return
        if path == '/api/tree':
            user = self._session_user()
            if not user:
                self._send_json({'error': 'Unauthorized'}, 401)
                return
            conn = db_conn()
            persons = [dict(r) for r in conn.execute('SELECT * FROM persons WHERE user_id = ? ORDER BY id DESC', (user['id'],)).fetchall()]
            relations = [dict(r) for r in conn.execute('SELECT * FROM relations WHERE user_id = ? ORDER BY id DESC', (user['id'],)).fetchall()]
            conn.close()
            self._send_json({'persons': persons, 'relations': relations})
            return
        if path in ('/', '/index.html'):
            return self._serve_static('index.html')
        if path == '/styles.css':
            return self._serve_static('styles.css')
        if path == '/app.js':
            return self._serve_static('app.js')
        return self._serve_static('index.html')

    def do_POST(self):
        path = urlparse(self.path).path
        body = self._parse_json()
        if path == '/api/auth/register':
            email = (body.get('email') or '').strip().lower()
            password = body.get('password') or ''
            if '@' not in email or len(password) < 6:
                return self._send_json({'error': 'Provide valid email and password >= 6'}, 400)
            salt = secrets.token_hex(16)
            password_hash = hash_password(password, salt)
            conn = db_conn()
            try:
                cur = conn.execute('INSERT INTO users (email, password_hash, salt) VALUES (?, ?, ?)', (email, password_hash, salt))
                user_id = cur.lastrowid
                token = secrets.token_urlsafe(32)
                conn.execute('INSERT INTO sessions (token, user_id) VALUES (?, ?)', (token, user_id))
                conn.commit()
                conn.close()
                return self._send_json({'id': user_id, 'email': email}, 200, f'session_token={token}; Path=/; HttpOnly; SameSite=Lax')
            except sqlite3.IntegrityError:
                conn.close()
                return self._send_json({'error': 'Email already exists'}, 409)

        if path == '/api/auth/login':
            email = (body.get('email') or '').strip().lower()
            password = body.get('password') or ''
            conn = db_conn()
            user = conn.execute('SELECT * FROM users WHERE email = ?', (email,)).fetchone()
            if not user or hash_password(password, user['salt']) != user['password_hash']:
                conn.close()
                return self._send_json({'error': 'Invalid credentials'}, 401)
            token = secrets.token_urlsafe(32)
            conn.execute('INSERT INTO sessions (token, user_id) VALUES (?, ?)', (token, user['id']))
            conn.commit()
            conn.close()
            return self._send_json({'id': user['id'], 'email': user['email']}, 200, f'session_token={token}; Path=/; HttpOnly; SameSite=Lax')

        if path == '/api/auth/logout':
            cookies = SimpleCookie(self.headers.get('Cookie', ''))
            token = cookies.get('session_token')
            if token:
                conn = db_conn()
                conn.execute('DELETE FROM sessions WHERE token = ?', (token.value,))
                conn.commit()
                conn.close()
            return self._send_json({'ok': True}, 200, 'session_token=; Path=/; Max-Age=0')

        user = self._session_user()
        if not user:
            return self._send_json({'error': 'Unauthorized'}, 401)

        if path == '/api/persons':
            full_name = (body.get('full_name') or '').strip()
            if not full_name:
                return self._send_json({'error': 'full_name is required'}, 400)
            conn = db_conn()
            cur = conn.execute(
                'INSERT INTO persons (user_id, full_name, birth_date, photo_url, gender, notes, x, y) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                (
                    user['id'],
                    full_name,
                    body.get('birth_date'),
                    body.get('photo_url'),
                    body.get('gender'),
                    body.get('notes'),
                    float(body.get('x', 80)),
                    float(body.get('y', 80)),
                ),
            )
            person = dict(conn.execute('SELECT * FROM persons WHERE id = ?', (cur.lastrowid,)).fetchone())
            conn.commit()
            conn.close()
            return self._send_json(person, 201)

        if path == '/api/relations':
            from_id = body.get('from_person_id')
            to_id = body.get('to_person_id')
            rel = body.get('relation_type')
            if not from_id or not to_id or not rel:
                return self._send_json({'error': 'from_person_id, to_person_id, relation_type required'}, 400)
            conn = db_conn()
            check = conn.execute('SELECT id FROM persons WHERE id = ? AND user_id = ?', (from_id, user['id'])).fetchone()
            check2 = conn.execute('SELECT id FROM persons WHERE id = ? AND user_id = ?', (to_id, user['id'])).fetchone()
            if not check or not check2:
                conn.close()
                return self._send_json({'error': 'Persons must belong to your account'}, 400)
            cur = conn.execute(
                'INSERT INTO relations (user_id, from_person_id, to_person_id, relation_type) VALUES (?, ?, ?, ?)',
                (user['id'], from_id, to_id, rel),
            )
            relation = dict(conn.execute('SELECT * FROM relations WHERE id = ?', (cur.lastrowid,)).fetchone())
            conn.commit()
            conn.close()
            return self._send_json(relation, 201)

        return self._send_json({'error': 'Not found'}, 404)

    def do_PATCH(self):
        path = urlparse(self.path).path
        if not path.startswith('/api/persons/'):
            return self._send_json({'error': 'Not found'}, 404)
        user = self._session_user()
        if not user:
            return self._send_json({'error': 'Unauthorized'}, 401)
        person_id = int(path.rsplit('/', 1)[1])
        body = self._parse_json()
        conn = db_conn()
        current = conn.execute('SELECT * FROM persons WHERE id = ? AND user_id = ?', (person_id, user['id'])).fetchone()
        if not current:
            conn.close()
            return self._send_json({'error': 'Person not found'}, 404)
        updated = {
            'full_name': body.get('full_name', current['full_name']),
            'birth_date': body.get('birth_date', current['birth_date']),
            'photo_url': body.get('photo_url', current['photo_url']),
            'gender': body.get('gender', current['gender']),
            'notes': body.get('notes', current['notes']),
            'x': float(body.get('x', current['x'])),
            'y': float(body.get('y', current['y'])),
        }
        conn.execute(
            'UPDATE persons SET full_name=?, birth_date=?, photo_url=?, gender=?, notes=?, x=?, y=? WHERE id=? AND user_id=?',
            (updated['full_name'], updated['birth_date'], updated['photo_url'], updated['gender'], updated['notes'], updated['x'], updated['y'], person_id, user['id']),
        )
        row = dict(conn.execute('SELECT * FROM persons WHERE id = ?', (person_id,)).fetchone())
        conn.commit()
        conn.close()
        return self._send_json(row)

    def do_DELETE(self):
        path = urlparse(self.path).path
        user = self._session_user()
        if not user:
            return self._send_json({'error': 'Unauthorized'}, 401)
        conn = db_conn()
        if path.startswith('/api/persons/'):
            person_id = int(path.rsplit('/', 1)[1])
            conn.execute('DELETE FROM relations WHERE user_id = ? AND (from_person_id = ? OR to_person_id = ?)', (user['id'], person_id, person_id))
            cur = conn.execute('DELETE FROM persons WHERE id = ? AND user_id = ?', (person_id, user['id']))
            conn.commit()
            conn.close()
            if not cur.rowcount:
                return self._send_json({'error': 'Person not found'}, 404)
            return self._send_json({'ok': True})
        if path.startswith('/api/relations/'):
            rel_id = int(path.rsplit('/', 1)[1])
            cur = conn.execute('DELETE FROM relations WHERE id = ? AND user_id = ?', (rel_id, user['id']))
            conn.commit()
            conn.close()
            if not cur.rowcount:
                return self._send_json({'error': 'Relation not found'}, 404)
            return self._send_json({'ok': True})
        conn.close()
        return self._send_json({'error': 'Not found'}, 404)


if __name__ == '__main__':
    init_db()
    port = int(os.getenv('PORT', '3000'))
    server = ThreadingHTTPServer(('0.0.0.0', port), Handler)
    print(f'Server running on http://localhost:{port}')
    server.serve_forever()
