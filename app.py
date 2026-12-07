import hashlib
import hmac
import json
import os
import secrets
import sqlite3
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

PASTA = Path(__file__).resolve().parent
BANCO = PASTA / 'banco.db'
SESSOES = {}
TIPOS = ['Alagamento', 'Buraco na rua', 'Iluminação pública', 'Coleta de lixo', 'Outro']


def conectar():
    conexao = sqlite3.connect(BANCO)
    conexao.row_factory = sqlite3.Row
    conexao.execute('PRAGMA foreign_keys = ON')
    return conexao


def gerar_senha(senha, sal=None):
    sal = sal or secrets.token_hex(16)
    codigo = hashlib.pbkdf2_hmac('sha256', senha.encode(), sal.encode(), 200000).hex()
    return sal + ':' + codigo


def conferir_senha(senha, codigo):
    return hmac.compare_digest(gerar_senha(senha, codigo.split(':')[0]), codigo)


def iniciar_banco():
    with conectar() as db:
        db.executescript((PASTA / 'banco.sql').read_text(encoding='utf-8'))
        if not db.execute('SELECT id FROM usuarios WHERE email = ?', ('admin@falabairro.local',)).fetchone():
            db.execute('INSERT INTO usuarios (nome, email, senha, admin) VALUES (?, ?, ?, 1)',
                       ('Administrador', 'admin@falabairro.local', gerar_senha(os.getenv('FALA_ADMIN_SENHA', 'admin123'))))


class Servidor(BaseHTTPRequestHandler):
    def responder(self, dados, status=200, cookie=None):
        corpo = json.dumps(dados, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(corpo)))
        self.send_header('Cache-Control', 'no-store')
        if cookie:
            self.send_header('Set-Cookie', cookie)
        self.end_headers()
        self.wfile.write(corpo)

    def token(self):
        cookie = SimpleCookie(self.headers.get('Cookie', ''))
        return cookie['sessao'].value if 'sessao' in cookie else ''

    def usuario(self, db):
        return db.execute('SELECT id, nome, email, admin FROM usuarios WHERE id = ?',
                          (SESSOES.get(self.token()),)).fetchone()

    def ler_json(self):
        tamanho = int(self.headers.get('Content-Length', 0))
        if tamanho < 1 or tamanho > 16000:
            raise ValueError('Dados inválidos.')
        dados = json.loads(self.rfile.read(tamanho))
        if not isinstance(dados, dict):
            raise ValueError('Dados inválidos.')
        return dados

    def do_GET(self):
        caminho = urlsplit(self.path).path
        arquivos = {'/': ('index.html', 'text/html'), '/style.css': ('style.css', 'text/css'),
                    '/script.js': ('script.js', 'application/javascript')}
        if caminho in arquivos:
            nome, tipo = arquivos[caminho]
            corpo = (PASTA / 'static' / nome).read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', tipo + '; charset=utf-8')
            self.send_header('Content-Length', str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)
            return
        with conectar() as db:
            usuario = self.usuario(db)
            if caminho == '/api/sessao':
                return self.responder({'usuario': dict(usuario) if usuario else None})
            if caminho == '/api/denuncias':
                if not usuario:
                    return self.responder({'erro': 'Faça login.'}, 401)
                sql = '''SELECT d.id, d.tipo, d.descricao, d.criado_em, u.nome AS morador
                         FROM denuncias d JOIN usuarios u ON u.id = d.usuario_id'''
                if usuario['admin']:
                    linhas = db.execute(sql + ' ORDER BY d.id DESC').fetchall()
                else:
                    linhas = db.execute(sql + ' WHERE d.usuario_id = ? ORDER BY d.id DESC', (usuario['id'],)).fetchall()
                return self.responder({'denuncias': [dict(linha) for linha in linhas]})
        self.responder({'erro': 'Página não encontrada.'}, 404)

    def do_POST(self):
        self.alterar()

    def do_PUT(self):
        self.alterar()

    def do_DELETE(self):
        self.alterar()

    def alterar(self):
        # A API aceita alterações somente da própria página local.
        origem = self.headers.get('Origin')
        if origem and origem != 'http://' + self.headers.get('Host', ''):
            return self.responder({'erro': 'Origem não permitida.'}, 403)
        caminho = urlsplit(self.path).path
        try:
            dados = self.ler_json() if self.command != 'DELETE' else {}
            with conectar() as db:
                if self.command == 'POST' and caminho == '/api/cadastro':
                    nome = str(dados.get('nome', '')).strip()
                    email = str(dados.get('email', '')).strip().lower()
                    senha = str(dados.get('senha', ''))
                    if not nome or len(nome) > 100 or '@' not in email or len(email) > 150 or not 6 <= len(senha) <= 128:
                        return self.responder({'erro': 'Preencha nome, e-mail e senha de pelo menos 6 caracteres.'}, 400)
                    try:
                        db.execute('INSERT INTO usuarios (nome, email, senha) VALUES (?, ?, ?)', (nome, email, gerar_senha(senha)))
                    except sqlite3.IntegrityError:
                        return self.responder({'erro': 'E-mail já cadastrado.'}, 409)
                    return self.responder({'mensagem': 'Conta criada. Faça login.'}, 201)
                if self.command == 'POST' and caminho == '/api/login':
                    email = str(dados.get('email', '')).strip().lower()
                    senha = str(dados.get('senha', ''))
                    conta = db.execute('SELECT * FROM usuarios WHERE email = ?', (email,)).fetchone()
                    if not conta or not conferir_senha(senha, conta['senha']):
                        return self.responder({'erro': 'E-mail ou senha incorretos.'}, 401)
                    SESSOES.pop(self.token(), None)
                    token = secrets.token_urlsafe(32)
                    SESSOES[token] = conta['id']
                    usuario = {k: conta[k] for k in ('id', 'nome', 'email', 'admin')}
                    return self.responder({'usuario': usuario}, cookie=f'sessao={token}; Path=/; HttpOnly; SameSite=Strict')
                if self.command == 'POST' and caminho == '/api/sair':
                    SESSOES.pop(self.token(), None)
                    return self.responder({'mensagem': 'Sessão encerrada.'}, cookie='sessao=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict')
                usuario = self.usuario(db)
                if not usuario:
                    return self.responder({'erro': 'Faça login.'}, 401)
                if caminho == '/api/denuncias' and self.command == 'POST':
                    if usuario['admin']:
                        return self.responder({'erro': 'Use uma conta de morador para registrar.'}, 403)
                    tipo, descricao = self.validar_denuncia(dados)
                    db.execute('INSERT INTO denuncias (usuario_id, tipo, descricao) VALUES (?, ?, ?)',
                               (usuario['id'], tipo, descricao))
                    return self.responder({'mensagem': 'Denúncia registrada.'}, 201)
                if caminho.startswith('/api/denuncias/') and self.command in ('PUT', 'DELETE'):
                    identificador = int(caminho.split('/')[-1])
                    denuncia = db.execute('SELECT * FROM denuncias WHERE id = ?', (identificador,)).fetchone()
                    if not denuncia or (not usuario['admin'] and denuncia['usuario_id'] != usuario['id']):
                        return self.responder({'erro': 'Denúncia não encontrada.'}, 404)
                    if self.command == 'DELETE':
                        db.execute('DELETE FROM denuncias WHERE id = ?', (identificador,))
                        return self.responder({'mensagem': 'Denúncia excluída.'})
                    tipo, descricao = self.validar_denuncia(dados)
                    db.execute('UPDATE denuncias SET tipo = ?, descricao = ? WHERE id = ?', (tipo, descricao, identificador))
                    return self.responder({'mensagem': 'Denúncia atualizada.'})
                return self.responder({'erro': 'Operação não encontrada.'}, 404)
        except (ValueError, TypeError):
            return self.responder({'erro': 'Informe dados válidos.'}, 400)

    @staticmethod
    def validar_denuncia(dados):
        tipo = str(dados.get('tipo', ''))
        descricao = str(dados.get('descricao', '')).strip()
        if tipo not in TIPOS or not 5 <= len(descricao) <= 1000:
            raise ValueError('Denúncia inválida.')
        return tipo, descricao


if __name__ == '__main__':
    iniciar_banco()
    print('Fala Bairro: http://127.0.0.1:8000')
    print('Pressione Ctrl+C para encerrar.')
    ThreadingHTTPServer(('127.0.0.1', 8000), Servidor).serve_forever()
