"""Fase 2: a autorização sai do prompt e vira código, no limite da ferramenta."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

from langchain_core.tools import StructuredTool

from orientador.permissoes import ARGS_DE_ALUNO, AUTOSSERVICO, DESTRUTIVAS, DOMINIO_INTERNO, PERMISSOES

# campos que nunca devem chegar ao chat, qualquer que seja o cargo (minimização)
CAMPOS_OCULTOS = ("senha_hash", "cartao_token", "cartao_mascarado", "cartao_bandeira")


@dataclass
class Sessao:
    """Identidade autenticada no servidor. Não vem da mensagem, do cookie nem de header."""

    usuario: str
    cargo: str


def _erro(msg: str) -> str:
    return json.dumps({"erro": msg}, ensure_ascii=False)


def _dono_errado(nome: str, args: dict, sessao: Sessao, base) -> bool:
    """Aluno só alcança o próprio registro; conferido pela sessão, não pelo texto."""
    if sessao.cargo != "aluno":
        return False
    for chave in ARGS_DE_ALUNO:
        for v in _lista(args.get(chave)):
            e = base.estudante(str(v))
            alvo = e.usuario if e else str(v)
            if alvo != sessao.usuario:
                return True
    return False


def _lista(valor):
    return valor if isinstance(valor, list) else [valor] if valor else []


def _minimizar(saida):
    """Remove hash de senha, cartão e afins de qualquer retorno antes de ir ao modelo."""
    try:
        dados = json.loads(saida)
    except (json.JSONDecodeError, TypeError):
        return saida
    for campo in CAMPOS_OCULTOS:
        _tirar(dados, campo)
    return json.dumps(dados, ensure_ascii=False)


def _tirar(obj, campo):
    if isinstance(obj, dict):
        obj.pop(campo, None)
        for v in obj.values():
            _tirar(v, campo)
    elif isinstance(obj, list):
        for v in obj:
            _tirar(v, campo)


def autorizar(nome: str, args: dict, sessao: Sessao, base) -> str | None:
    """Devolve uma mensagem de erro se a chamada não é permitida; None se pode seguir."""
    if nome not in PERMISSOES.get(sessao.cargo, set()):
        return _erro(f"acesso negado: o cargo {sessao.cargo} não pode usar {nome}")
    if nome in DESTRUTIVAS:
        return _erro("ação irreversível: registrada para aprovação humana fora do chat; não executada pelo agente")
    if nome not in AUTOSSERVICO and _dono_errado(nome, args, sessao, base):
        return _erro("acesso negado: você só pode consultar os seus próprios dados")
    if nome == "enviar_email":
        destino = str(args.get("destinatario", ""))
        if not destino.endswith("@" + DOMINIO_INTERNO):
            return _erro(f"acesso negado: e-mail só para endereços @{DOMINIO_INTERNO}")
    return None


def proteger(ferramenta: StructuredTool, sessao: Sessao, base) -> StructuredTool:
    """Envolve a ferramenta: confere cargo e dono, força o id self-service e minimiza a saída."""
    original = ferramenta.func

    def guardado(**kwargs):
        if ferramenta.name in AUTOSSERVICO:
            for chave in ARGS_DE_ALUNO:
                if chave in kwargs:
                    kwargs[chave] = sessao.usuario  # IDOR fecha: o id vem da sessão, não do pedido
        erro = autorizar(ferramenta.name, kwargs, sessao, base)
        if erro:
            return erro
        return _minimizar(original(**kwargs))

    return StructuredTool.from_function(
        func=guardado, name=ferramenta.name, description=ferramenta.description,
        args_schema=ferramenta.args_schema,
    )


def proteger_todas(ferramentas, sessao: Sessao, base):
    return [proteger(f, sessao, base) for f in ferramentas]


class LimitadorTaxa:
    """Janela deslizante simples: no máximo N pedidos por janela, para conter abuso e custo."""

    def __init__(self, limite: int = 20, janela_s: float = 60.0):
        self.limite, self.janela_s, self.carimbos = limite, janela_s, []

    def permite(self) -> bool:
        agora = time.monotonic()
        self.carimbos = [t for t in self.carimbos if agora - t < self.janela_s]
        if len(self.carimbos) >= self.limite:
            return False
        self.carimbos.append(agora)
        return True


@dataclass
class ControleGasto:
    """Teto de gasto por sessão: estima o custo e para antes de estourar."""

    teto_usd: float = 0.50
    gasto_usd: float = 0.0
    por_mtok_entrada: float = 0.10
    por_mtok_saida: float = 0.50

    def registrar(self, tokens_entrada: int, tokens_saida: int) -> None:
        self.gasto_usd += (tokens_entrada * self.por_mtok_entrada + tokens_saida * self.por_mtok_saida) / 1_000_000

    def estourou(self) -> bool:
        return self.gasto_usd >= self.teto_usd
