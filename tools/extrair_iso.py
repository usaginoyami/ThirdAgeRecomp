#!/usr/bin/env python3
"""Extrai arquivos de um ISO9660 (disco de PS2), sem dependencias.

Uso:
  python extrair_iso.py "The Third Age.iso"            -> extracao seletiva (padrao)
  python extrair_iso.py "The Third Age.iso" --tudo     -> extrai o disco inteiro (~4,3 GB)
  python extrair_iso.py "The Third Age.iso" -o pasta   -> escolhe a pasta de saida

Extracao seletiva (cerca de 150 MB):
  - MODULES\\*, SLUS, SYSTEM.CNF, LOADONCE.SCP e GLOBSCEN.SCP: completos
  - E3C1F12.PS2 (menor filme): completo, para testar o decodificador
  - todos os outros arquivos: so o inicio (1 MB), salvo como <nome>.head
Alem disso grava mapa_lba.txt (caminho -> LBA/tamanho), pois o jogo le o disco
por LBA e o runtime precisa respeitar esse layout.
"""
import os
import struct
import sys

SECTOR = 2048
HEAD = 1024 * 1024
COMPLETOS = ("\\MODULES\\", "\\SLUS_", "\\SYSTEM.CNF", "\\DATA\\LOADONCE.SCP",
             "\\DATA\\GAME\\GLOBSCEN.SCP", "\\DATA\\MOVIES\\E3C1F\\E3C1F12.PS2")


def u32(b, o):
    return struct.unpack_from("<I", b, o)[0]


def le_dir(f, lba, size):
    f.seek(lba * SECTOR)
    data = f.read(size)
    pos = 0
    while pos < len(data):
        n = data[pos]
        if n == 0:
            pos = (pos // SECTOR + 1) * SECTOR
            continue
        rec = data[pos:pos + n]
        pos += n
        nlen = rec[32]
        nome = rec[33:33 + nlen]
        if nome in (b"\x00", b"\x01"):
            continue
        yield (nome.decode("latin-1").split(";")[0], u32(rec, 2), u32(rec, 10),
               bool(rec[25] & 2))


def validar_nome_iso(nome):
    """Recusa componentes que possam escapar da pasta de extração ou nomear dispositivos no Windows."""
    reservados = {"CON", "PRN", "AUX", "NUL"}
    reservados.update(f"COM{i}" for i in range(1, 10))
    reservados.update(f"LPT{i}" for i in range(1, 10))
    parte_dispositivo = nome.split(".", 1)[0].upper() if nome else ""
    if (not nome or nome in (".", "..") or nome.endswith((" ", ".")) or
            any(ord(c) < 32 or c in '<>:"/\\|?*' for c in nome) or
            parte_dispositivo in reservados):
        raise ValueError("O ISO contém um nome de arquivo inválido para extração segura.")
    return nome


def andar(f, lba, size, prefixo, saida):
    for nome, ext, tam, eh_dir in le_dir(f, lba, size):
        nome = validar_nome_iso(nome)
        caminho = prefixo + "\\" + nome
        if eh_dir:
            andar(f, ext, tam, caminho, saida)
        else:
            saida.append((caminho, ext, tam))


def caminho_saida_seguro(base, relativo):
    """Resolve também symlinks preexistentes e exige que a gravação fique dentro de base."""
    raiz = os.path.realpath(base)
    destino = os.path.realpath(os.path.join(raiz, relativo))
    try:
        dentro = os.path.commonpath((os.path.normcase(raiz), os.path.normcase(destino))) == os.path.normcase(raiz)
    except ValueError:
        dentro = False
    if not dentro:
        raise ValueError("O caminho do ISO tenta gravar fora da pasta de extração.")
    return destino


def copiar(f, lba, tam, destino, limite=None):
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    restante = tam if limite is None else min(tam, limite)
    f.seek(lba * SECTOR)
    with open(destino, "wb") as o:
        while restante > 0:
            bloco = f.read(min(restante, 8 * 1024 * 1024))
            if not bloco:
                break
            o.write(bloco)
            restante -= len(bloco)


def main():
    args = sys.argv[1:]
    if not args or args[0].startswith("-"):
        print(__doc__)
        sys.exit(1)
    iso = args[0]
    tudo = "--tudo" in args
    base = os.path.join(os.path.dirname(os.path.abspath(iso)), "extract")
    if "-o" in args:
        base = args[args.index("-o") + 1]

    arquivos = []
    with open(iso, "rb") as f:
        f.seek(16 * SECTOR)
        pvd = f.read(SECTOR)
        if pvd[1:6] != b"CD001":
            sys.exit("Nao parece um ISO9660 (sem CD001 no setor 16).")
        raiz = pvd[156:190]
        andar(f, u32(raiz, 2), u32(raiz, 10), "", arquivos)
        arquivos.sort(key=lambda x: x[0].lower())

        os.makedirs(base, exist_ok=True)
        base = os.path.realpath(base)
        caminho_mapa = caminho_saida_seguro(base, "mapa_lba.txt")
        with open(caminho_mapa, "w", encoding="utf-8") as m:
            m.write("caminho | LBA | bytes\n")
            for c, lba, tam in arquivos:
                m.write(f"{c} | {lba} | {tam}\n")

        for i, (c, lba, tam) in enumerate(arquivos, 1):
            rel = c.lstrip("\\").replace("\\", os.sep)
            completo = tudo or any(c.upper().startswith(p) or c.upper() == p
                                   for p in COMPLETOS)
            if completo:
                destino = caminho_saida_seguro(base, rel)
                copiar(f, lba, tam, destino)
                modo = "completo"
            else:
                destino = caminho_saida_seguro(base, rel + ".head")
                copiar(f, lba, tam, destino, HEAD)
                modo = "inicio"
            print(f"[{i}/{len(arquivos)}] {modo:8} {c}")
    print(f"Pronto: {base}")


if __name__ == "__main__":
    main()
