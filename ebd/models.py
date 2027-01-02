from datetime import datetime
from flask_login import UserMixin
from sqlalchemy import Identity
from ebd import database, login_manager


# =========================
# LOGIN
# =========================
@login_manager.user_loader
def load_usuario(id_usuario):
    return Usuario.query.get(int(id_usuario))


# =========================
# USUARIO
# =========================
class Usuario(database.Model, UserMixin):
    __tablename__ = "usuario"

    id = database.Column(
        database.Integer,
        Identity(),
        primary_key=True
    )

    usarname = database.Column(database.String, nullable=False)
    email = database.Column(database.String, nullable=False)
    congregacao = database.Column(database.String, nullable=False)
    senha = database.Column(database.String, nullable=False)
    is_admin = database.Column(database.Boolean, default=False)

    pedidos = database.relationship("Pedido", back_populates="usuario")


# =========================
# PEDIDO
# =========================
class Pedido(database.Model):
    __tablename__ = "pedido"

    id = database.Column(
        database.Integer,
        Identity(),
        primary_key=True
    )

    id_usuario = database.Column(
        database.Integer,
        database.ForeignKey("usuario.id"),
        nullable=False
    )

    congregacao = database.Column(database.String, nullable=False)
    data = database.Column(database.DateTime, default=datetime.utcnow)
    total = database.Column(database.Float, nullable=False)

    usuario = database.relationship("Usuario", back_populates="pedidos")

    itens = database.relationship(
        "ItemPedido",
        back_populates="pedido",
        cascade="all, delete-orphan"
    )

    pagamentos = database.relationship(
        "Pagamento",
        back_populates="pedido",
        cascade="all, delete-orphan"
    )

    @property
    def total_pago(self):
        return sum(p.valor_pago for p in self.pagamentos)

    @property
    def saldo_restante(self):
        return self.total - self.total_pago

    @property
    def quitado(self):
        return self.saldo_restante <= 0


# =========================
# ITEM_PEDIDO
# =========================
class ItemPedido(database.Model):
    __tablename__ = "item_pedido"

    id = database.Column(
        database.Integer,
        Identity(),
        primary_key=True
    )

    id_pedido = database.Column(
        database.Integer,
        database.ForeignKey("pedido.id"),
        nullable=False
    )

    produto = database.Column(database.String, nullable=False)
    codigo = database.Column(database.Integer, nullable=False)
    quantidade = database.Column(database.Integer, nullable=False)
    preco_unitario = database.Column(database.Float, nullable=False)
    subtotal = database.Column(database.Float, nullable=False)

    pedido = database.relationship("Pedido", back_populates="itens")


# =========================
# CAIXA
# =========================
class Caixa(database.Model):
    __tablename__ = "caixa"

    id = database.Column(
        database.Integer,
        Identity(),
        primary_key=True
    )

    descricao = database.Column(database.String(200), nullable=False)
    valor = database.Column(database.Float, nullable=False)
    data = database.Column(database.DateTime, default=datetime.utcnow)

    # 👇 CAMPO NOVO (opcional, só para pagamentos)
    id_pedido = database.Column(
        database.Integer,
        database.ForeignKey("pedido.id"),
        nullable=True
    )


# =========================
# PAGAMENTO
# =========================
class Pagamento(database.Model):
    __tablename__ = "pagamento"

    id = database.Column(
        database.Integer,
        Identity(),
        primary_key=True
    )

    id_pedido = database.Column(
        database.Integer,
        database.ForeignKey("pedido.id"),
        nullable=False
    )

    valor_pago = database.Column(database.Float, nullable=False)
    data = database.Column(database.DateTime, default=datetime.utcnow)

    pedido = database.relationship("Pedido", back_populates="pagamentos")



# =========================
# CADERNETA EBD
# =========================

class Turma(database.Model):
    __tablename__ = "turma"
    __table_args__ = (database.UniqueConstraint("congregacao_id", "nome"),)
    id = database.Column(database.Integer, Identity(), primary_key=True)
    congregacao_id = database.Column(database.String, nullable=False)
    nome = database.Column(database.String(100), nullable=False)


class Aluno(database.Model):
    __tablename__ = "aluno"
    id = database.Column(database.Integer, Identity(), primary_key=True)
    turma_id = database.Column(database.Integer, database.ForeignKey("turma.id"), nullable=False)
    nome = database.Column(database.String(100), nullable=False)
    ativo = database.Column(database.Integer, nullable=False, default=1, server_default="1")


class Professor(database.Model):
    __tablename__ = "professor"
    id = database.Column(database.Integer, Identity(), primary_key=True)
    congregacao_id = database.Column(database.String, nullable=False)
    nome = database.Column(database.String(100), nullable=False)


class Aula(database.Model):
    __tablename__ = "aula"
    __table_args__ = (database.UniqueConstraint("turma_id", "data"),)
    id = database.Column(database.Integer, Identity(), primary_key=True)
    turma_id = database.Column(database.Integer, database.ForeignKey("turma.id"), nullable=False)
    data = database.Column(database.String(10), nullable=False)
    professor_id = database.Column(database.Integer, database.ForeignKey("professor.id"), nullable=True)


class Presenca(database.Model):
    __tablename__ = "presenca"
    aula_id = database.Column(database.Integer, database.ForeignKey("aula.id"), primary_key=True)
    aluno_id = database.Column(database.Integer, database.ForeignKey("aluno.id"), primary_key=True)
    presente = database.Column(database.Integer, nullable=False)


class AulaProfessor(database.Model):
    __tablename__ = "aula_professor"
    aula_id = database.Column(database.Integer, database.ForeignKey("aula.id"), primary_key=True)
    professor_id = database.Column(database.Integer, database.ForeignKey("professor.id"), primary_key=True)


class Oferta(database.Model):
    __tablename__ = "oferta"
    turma_id = database.Column(database.Integer, database.ForeignKey("turma.id"), primary_key=True)
    data = database.Column(database.String(10), nullable=False, primary_key=True)
    centavos = database.Column(database.Integer, nullable=False)


class PermissaoCaderneta(database.Model):
    __tablename__ = "permissao"
    usuario_id = database.Column(database.Integer, primary_key=True)
    email = database.Column(database.String, primary_key=True)


class ResponsavelCaderneta(database.Model):
    __tablename__ = "responsavel"
    usuario_id = database.Column(database.Integer, primary_key=True)
    email = database.Column(database.String, primary_key=True)


class ProfessorTurma(database.Model):
    __tablename__ = "professor_turma"
    professor_id = database.Column(database.Integer, database.ForeignKey("professor.id"), primary_key=True)
    turma_id = database.Column(database.Integer, database.ForeignKey("turma.id"), nullable=False)


class Visita(database.Model):
    __tablename__ = "visita"
    turma_id = database.Column(database.Integer, database.ForeignKey("turma.id"), primary_key=True)
    data = database.Column(database.String(10), primary_key=True)
    quantidade = database.Column(database.Integer, nullable=False)
