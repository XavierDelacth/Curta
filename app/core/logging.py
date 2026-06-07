import logging
import sys
from pathlib import Path


def setup_logging() -> None:
    """
    Configura o sistema de logging da aplicação.

    Saídas:
      - stdout  → visível no terminal durante desenvolvimento
      - logs/curtastream.log → ficheiro persistente para análise posterior

    Formato:
      2024-06-10 14:32:01 | INFO     | app.services.compression | Compressão concluída em 4.2s
    """

    # garantir que a pasta logs/ existe antes de criar o FileHandler
    Path("logs").mkdir(exist_ok=True)

    fmt = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
    date_fmt = "%Y-%m-%d %H:%M:%S"

    # handler 1: terminal
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.DEBUG)
    console_handler.setFormatter(logging.Formatter(fmt, datefmt=date_fmt))

    # handler 2: ficheiro rotativo simples
    file_handler = logging.FileHandler(
        "logs/curtastream.log",
        encoding="utf-8",
    )
    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(logging.Formatter(fmt, datefmt=date_fmt))

    # configuração raiz
    logging.basicConfig(
        level=logging.INFO,
        handlers=[console_handler, file_handler],
    )

    # silenciar loggers muito verbosos de bibliotecas externas
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy.pool").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("passlib").setLevel(logging.WARNING)

    # logger da própria aplicação em DEBUG (mais detalhe durante desenvolvimento)
    logging.getLogger("app").setLevel(logging.DEBUG)


def get_logger(name: str) -> logging.Logger:
    """
    Atalho para obter um logger com o nome correcto em qualquer módulo.

    Uso:
        from app.core.logging import get_logger
        logger = get_logger(__name__)
        logger.info("Upload recebido")
        logger.error("Falha na compressão: %s", erro)
    """
    return logging.getLogger(name)
