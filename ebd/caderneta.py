"""Caderneta EBD (Blueprint). Veja o LEIAME para integrar ao site."""
import os
import secrets
import sqlite3
from datetime import date
from decimal import Decimal, InvalidOperation

from flask import (Blueprint, abort, current_app, flash, g, redirect,
                   render_template, request, session, url_for)

bp = Blueprint("caderneta", __name__, url_prefix="/caderneta",
               template_folder="templates")

SCHEMA = """
CREATE TABLE IF NOT EXISTS turma(id INTEGER PRIMARY KEY, congregacao_id TEXT NOT NULL,
  nome TEXT NOT NULL, UNIQUE(congregacao_id, nome));
CREATE TABLE IF NOT EXISTS aluno(id INTEGER PRIMARY KEY, turma_id INTEGER NOT NULL REFERENCES turma,
  nome TEXT NOT NULL, ativo INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS professor(id INTEGER PRIMARY KEY, congregacao_id TEXT NOT NULL,
  nome TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS aula(id INTEGER PRIMARY KEY, turma_id INTEGER NOT NULL REFERENCES turma,
  data TEXT NOT NULL, professor_id INTEGER REFERENCES professor, UNIQUE(turma_id, data));
CREATE TABLE IF NOT EXISTS presenca(aula_id INTEGER NOT NULL REFERENCES aula,
  aluno_id INTEGER NOT NULL REFERENCES aluno, presente INTEGER NOT NULL,
  PRIMARY KEY(aula_id, aluno_id));
CREATE TABLE IF NOT EXISTS aula_professor(aula_id INTEGER NOT NULL REFERENCES aula,
  professor_id INTEGER NOT NULL REFERENCES professor, PRIMARY KEY(aula_id, professor_id));
CREATE TABLE IF NOT EXISTS oferta(turma_id INTEGER NOT NULL REFERENCES turma, data TEXT NOT NULL,
  centavos INTEGER NOT NULL, PRIMARY KEY(turma_id, data));
CREATE TABLE IF NOT EXISTS permissao(usuario_id INTEGER NOT NULL, email TEXT NOT NULL,
  PRIMARY KEY(usuario_id, email));
INSERT OR IGNORE INTO aula_professor SELECT id, professor_id FROM aula WHERE professor_id IS NOT NULL;
UPDATE aula SET professor_id=NULL;
"""


def conectar(caminho):
    con = sqlite3.connect(caminho)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def db():
    if "cad_db" not in g:
        g.cad_db = conectar(current_app.config["CADERNETA_DB"])
    return g.cad_db


@bp.record_once
def iniciar(estado):
    con = conectar(estado.app.config["CADERNETA_DB"])
    con.executescript(SCHEMA)
    con.close()


@bp.teardown_app_request
def fechar(_erro):
    con = g.pop("cad_db", None)
    if con:
        con.close()


@bp.before_request
def controlar_acesso():
    """Define g.cong, a única congregação que as consultas podem usar."""
    usuario = current_app.config["CADERNETA_USUARIO"]()
    if not usuario:
        abort(401)
    g.admin = "admin" in usuario["permissoes"]
    if not g.admin and "caderneta" not in usuario["permissoes"]:
        abort(403)
    g.congregacoes = current_app.config["CADERNETA_CONGREGACOES"]()
    g.cong = usuario["congregacao_id"]
    if g.admin:  # só o admin pode trocar de congregação
        escolha = request.args.get("cong")
        if escolha in g.congregacoes:
            session["cad_cong"] = escolha
        g.cong = session.get("cad_cong", g.cong)
    session.setdefault("cad_csrf", secrets.token_hex(16))
    if request.endpoint == "caderneta.permissao":
        if not g.admin or request.form.get("csrf") != session["cad_csrf"]:
            abort(403)
        return
    if g.admin and g.cong not in g.congregacoes:
        g.cong = next(iter(g.congregacoes), None)
    if g.cong not in g.congregacoes:
        abort(403)
    session.setdefault("cad_csrf", secrets.token_hex(16))
    if request.method == "POST":
        if request.form.get("csrf") != session["cad_csrf"]:
            abort(400)
        # impede gravar na congregação errada se o admin trocou em outra aba
        if request.form.get("cong") != g.cong:
            abort(409)


def um(sql, *p):
    linha = db().execute(sql, p).fetchone()
    if linha is None:
        abort(404)
    return linha


def todos(sql, *p):
    return db().execute(sql, p).fetchall()


def turma_da_cong(turma_id):
    return um("SELECT * FROM turma WHERE id=? AND congregacao_id=?", turma_id, g.cong)


def ler_data(texto, padrao):
    try:
        return date.fromisoformat(texto).isoformat() if texto else padrao
    except ValueError:
        abort(400)


def nome_do_form():
    nome = request.form.get("nome", "").strip()[:100]
    if not nome:
        abort(400)
    return nome


def gravar(sql, *p):
    with db():
        db().execute(sql, p)


@bp.get("/")
def inicio():
    return render_template(
        "caderneta/inicio.html",
        turmas=todos("SELECT t.*, COUNT(a.id) total FROM turma t LEFT JOIN aluno a "
                     "ON a.turma_id=t.id AND a.ativo=1 WHERE congregacao_id=? "
                     "GROUP BY t.id ORDER BY t.nome", g.cong),
        alunos=todos("SELECT a.*, t.nome turma FROM aluno a JOIN turma t ON t.id=a.turma_id "
                     "WHERE congregacao_id=? ORDER BY t.nome, a.nome", g.cong),
        professores=todos("SELECT * FROM professor WHERE congregacao_id=? ORDER BY nome", g.cong))


@bp.post("/turmas")
def nova_turma():
    try:
        gravar("INSERT INTO turma(congregacao_id, nome) VALUES(?,?)", g.cong, nome_do_form())
        flash("Turma criada.")
    except sqlite3.IntegrityError:
        flash("Já existe uma turma com esse nome.")
    return redirect(url_for(".inicio"))


@bp.post("/alunos")
def novo_aluno():
    turma = turma_da_cong(request.form.get("turma_id", type=int))
    gravar("INSERT INTO aluno(turma_id, nome) VALUES(?,?)", turma["id"], nome_do_form())
    flash("Aluno cadastrado.")
    return redirect(url_for(".inicio"))


@bp.post("/alunos/<int:aluno_id>/status")
def status_aluno(aluno_id):
    um("SELECT a.id FROM aluno a JOIN turma t ON t.id=a.turma_id "
       "WHERE a.id=? AND congregacao_id=?", aluno_id, g.cong)
    gravar("UPDATE aluno SET ativo = 1 - ativo WHERE id=?", aluno_id)
    return redirect(url_for(".inicio"))


@bp.post("/professores")
def novo_professor():
    gravar("INSERT INTO professor(congregacao_id, nome) VALUES(?,?)", g.cong, nome_do_form())
    flash("Professor cadastrado.")
    return redirect(url_for(".inicio"))


@bp.route("/turmas/<int:turma_id>/chamada", methods=["GET", "POST"])
def chamada(turma_id):
    turma = turma_da_cong(turma_id)
    origem = request.form if request.method == "POST" else request.args
    dia = ler_data(origem.get("data"), date.today().isoformat())
    aula = db().execute("SELECT * FROM aula WHERE turma_id=? AND data=?",
                        (turma_id, dia)).fetchone()
    aula_id = aula["id"] if aula else None
    alunos = todos("SELECT a.id, a.nome, p.presente FROM aluno a LEFT JOIN presenca p "
                   "ON p.aluno_id=a.id AND p.aula_id=? WHERE a.turma_id=? "
                   "AND (a.ativo=1 OR p.aula_id IS NOT NULL) ORDER BY a.nome", aula_id, turma_id)
    if request.method == "POST":
        if not alunos:
            abort(400)
        profs = set(request.form.getlist("professor", type=int))
        for prof in profs:
            um("SELECT id FROM professor WHERE id=? AND congregacao_id=?", prof, g.cong)
        presentes = set(request.form.getlist("presente", type=int))
        with db():
            db().execute("INSERT OR IGNORE INTO aula(turma_id, data) VALUES(?,?)", (turma_id, dia))
            aula_id = um("SELECT id FROM aula WHERE turma_id=? AND data=?", turma_id, dia)["id"]
            db().executemany("INSERT OR REPLACE INTO presenca VALUES(?,?,?)",
                             [(aula_id, a["id"], a["id"] in presentes) for a in alunos])
            db().execute("DELETE FROM aula_professor WHERE aula_id=?", (aula_id,))
            db().executemany("INSERT INTO aula_professor VALUES(?,?)", [(aula_id, p) for p in profs])
        flash("Chamada salva.")
        return redirect(url_for(".relatorio_aula", aula_id=aula_id))
    return render_template("caderneta/chamada.html", turma=turma, dia=dia, alunos=alunos,
        marcados={r["professor_id"] for r in todos("SELECT professor_id FROM aula_professor WHERE aula_id=?", aula_id)},
        professores=todos("SELECT * FROM professor WHERE congregacao_id=? ORDER BY nome", g.cong))


@bp.get("/aulas/<int:aula_id>")
def relatorio_aula(aula_id):
    aula = um("SELECT au.*, t.nome turma FROM aula au "
              "JOIN turma t ON t.id=au.turma_id "
              "WHERE au.id=? AND t.congregacao_id=?", aula_id, g.cong)
    lista = todos("SELECT a.nome, p.presente FROM presenca p JOIN aluno a ON a.id=p.aluno_id "
                  "WHERE p.aula_id=? ORDER BY a.nome", aula_id)
    dia = um("SELECT COALESCE(SUM(o.centavos),0) total FROM oferta o JOIN turma t ON t.id=o.turma_id "
             "WHERE o.data=? AND t.congregacao_id=?", aula["data"], g.cong)["total"]
    oferta = um("SELECT COALESCE(SUM(centavos),0) total FROM oferta WHERE turma_id=? AND data=?",
                aula["turma_id"], aula["data"])["total"]
    professores = todos("SELECT p.nome FROM aula_professor ap JOIN professor p ON p.id=ap.professor_id "
                        "WHERE ap.aula_id=? ORDER BY p.nome", aula_id)
    return render_template("caderneta/aula.html", aula=aula, oferta=oferta, oferta_dia=dia,
                           professores=[p["nome"] for p in professores],
                           presentes=[x for x in lista if x["presente"]],
                           ausentes=[x for x in lista if not x["presente"]])


@bp.get("/relatorio")
def relatorio():
    hoje = date.today()
    ini = ler_data(request.args.get("inicio"), hoje.replace(day=1).isoformat())
    fim = ler_data(request.args.get("fim"), hoje.isoformat())
    turma_id = request.args.get("turma", type=int)
    base = ("FROM aula au JOIN turma t ON t.id=au.turma_id JOIN presenca p ON p.aula_id=au.id "
            "JOIN aluno a ON a.id=p.aluno_id "
            "WHERE t.congregacao_id=? AND au.data BETWEEN ? AND ?")
    params = [g.cong, ini, fim]
    if turma_id:
        base += " AND t.id=?"
        params.append(turma_id)
    soma = "SUM(p.presente) presentes, SUM(1-p.presente) ausentes "
    filtro, fp = "t.congregacao_id=? AND {d} BETWEEN ? AND ?", [g.cong, ini, fim]
    if turma_id:
        filtro += " AND t.id=?"
        fp.append(turma_id)
    ofertas = todos("SELECT o.data, SUM(o.centavos) total FROM oferta o JOIN turma t ON t.id=o.turma_id "
                    f"WHERE {filtro.format(d='o.data')} GROUP BY o.data ORDER BY o.data DESC", *fp)
    profs = todos("SELECT p.nome, COUNT(*) total FROM aula_professor ap JOIN professor p "
                  "ON p.id=ap.professor_id JOIN aula au ON au.id=ap.aula_id JOIN turma t "
                  f"ON t.id=au.turma_id WHERE {filtro.format(d='au.data')} GROUP BY p.id ORDER BY p.nome", *fp)
    return render_template("caderneta/geral.html", ofertas=ofertas, profs=profs, ini=ini, fim=fim, turma_id=turma_id,
        turmas=todos("SELECT * FROM turma WHERE congregacao_id=? ORDER BY nome", g.cong),
        aulas=todos("SELECT au.id, au.data, t.nome turma, (SELECT centavos FROM oferta o WHERE "
                    f"o.turma_id=au.turma_id AND o.data=au.data) oferta, {soma}{base} "
                    "GROUP BY au.id ORDER BY au.data DESC, t.nome", *params),
        alunos=todos(f"SELECT a.nome, t.nome turma, {soma}{base} "
                     "GROUP BY a.id ORDER BY t.nome, a.nome", *params))


@bp.app_template_filter("reais")
def reais(centavos):
    texto = f"{(centavos or 0) / 100:,.2f}"
    return "R$ " + texto.replace(",", "_").replace(".", ",").replace("_", ".")


def ler_centavos(texto):
    texto = texto.replace("R$", "").replace(" ", "")
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    try:
        valor = Decimal(texto)
    except InvalidOperation:
        return None
    if not valor.is_finite() or not 0 <= valor < 1000000:
        return None
    return int(round(valor * 100))


@bp.route("/ofertas", methods=["GET", "POST"])
def ofertas():
    origem = request.form if request.method == "POST" else request.args
    dia = ler_data(origem.get("data"), date.today().isoformat())
    turmas = todos("SELECT t.id, t.nome, o.centavos FROM turma t LEFT JOIN oferta o "
                   "ON o.turma_id=t.id AND o.data=? WHERE t.congregacao_id=? ORDER BY t.nome", dia, g.cong)
    if request.method == "POST":
        valores = {}
        for t in turmas:
            texto = request.form.get(f"valor_{t['id']}", "").strip()
            valores[t["id"]] = ler_centavos(texto) if texto else None
            if texto and valores[t["id"]] is None:
                flash(f"Valor inválido em {t['nome']}. Nada foi salvo.")
                return redirect(url_for(".ofertas", data=dia))
        with db():
            for turma_id, centavos in valores.items():
                db().execute("DELETE FROM oferta WHERE turma_id=? AND data=?", (turma_id, dia))
                if centavos is not None:
                    db().execute("INSERT INTO oferta VALUES(?,?,?)", (turma_id, dia, centavos))
        flash("Ofertas salvas.")
        return redirect(url_for(".ofertas", data=dia))
    return render_template("caderneta/ofertas.html", dia=dia, turmas=turmas,
                           total=sum(t["centavos"] or 0 for t in turmas))


def tem_permissao(usuario):
    return db().execute("SELECT 1 FROM permissao WHERE usuario_id=? AND email=?",
                        (usuario.id, usuario.email)).fetchone() is not None


@bp.post("/permissao/<int:usuario_id>")
def permissao(usuario_id):
    from flask_login import current_user
    alvo = type(current_user._get_current_object()).query.get_or_404(usuario_id)
    sql = ("DELETE FROM permissao WHERE usuario_id=? AND email=?" if tem_permissao(alvo)
           else "INSERT INTO permissao VALUES(?,?)")
    gravar(sql, alvo.id, alvo.email)
    return redirect(url_for("painel_banco"))


@bp.app_context_processor
def variaveis_do_site():
    from flask_login import current_user
    if not current_user.is_authenticated:
        return {}
    session.setdefault("cad_csrf", secrets.token_hex(16))
    return {"cad_csrf": session["cad_csrf"], "tem_caderneta": tem_permissao,
            "cad_pode": current_user.is_admin or tem_permissao(current_user)}


def instalar(app):
    """Liga a caderneta ao login do site (Flask-Login)."""
    from flask_login import current_user

    def usuario():
        if not current_user.is_authenticated:
            return None
        permissoes = set()
        if current_user.is_admin:
            permissoes.add("admin")
        if tem_permissao(current_user):
            permissoes.add("caderneta")
        return {"congregacao_id": str(current_user.congregacao or ""),
                "permissoes": permissoes}

    def congregacoes():
        # o admin vê todas as congregações que têm algum usuário cadastrado
        modelo = type(current_user._get_current_object())
        usuarios = modelo.query.all() if current_user.is_admin else [current_user]
        nomes = sorted({str(u.congregacao) for u in usuarios if u.congregacao})
        return {nome: nome for nome in nomes}

    pasta = os.path.dirname(os.path.abspath(__file__))
    app.config.update(CADERNETA_DB=os.path.join(pasta, "caderneta.db"),
                      CADERNETA_USUARIO=usuario,
                      CADERNETA_CONGREGACOES=congregacoes)
    app.register_blueprint(bp)
