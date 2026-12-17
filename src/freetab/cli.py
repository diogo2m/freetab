"""Interface de linha de comando (CLI) do FreeTab."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

from rich.console import Console
from rich.table import Table

from freetab.archiver import archive_plan
from freetab.config import load_config
from freetab.engine import build_action_plan
from freetab.models import ActionPlan, BrowserSnapshot
from freetab.server import run_server

console = Console()


def _print_plan(plan: ActionPlan) -> None:
    console.print(
        f"\n[bold]Resumo do plano:[/bold] "
        f"[cyan]{len(plan.groups)} grupo(s)[/cyan], "
        f"[yellow]{len(plan.archives)} guia(s) para arquivar[/yellow], "
        f"[dim]{len(plan.skipped)} ignorada(s)[/dim]\n"
    )

    if plan.groups:
        table = Table(title="Agrupamentos (Tab Groups)")
        table.add_column("Janela", style="dim", justify="right")
        table.add_column("Grupo", style="bold cyan")
        table.add_column("Cor", style="magenta")
        table.add_column("Qtd", justify="right")
        table.add_column("Guias")
        for g in plan.groups:
            sample = "\n".join(f"• {t.title or t.url}" for t in g.tabs[:5])
            if len(g.tabs) > 5:
                sample += f"\n... (+{len(g.tabs) - 5})"
            table.add_row(str(g.window_id), g.group_name, g.color, str(len(g.tabs)), sample)
        console.print(table)

    if plan.archives:
        table = Table(title="Arquivamentos (Markdown)")
        table.add_column("Categoria", style="bold yellow")
        table.add_column("Fechar?", justify="center")
        table.add_column("Título")
        table.add_column("URL", style="dim")
        for a in plan.archives:
            table.add_row(
                a.category,
                "sim" if a.close_tab else "não",
                (a.tab.title or "-")[:50],
                a.tab.url[:70],
            )
        console.print(table)

    if plan.skipped:
        table = Table(title="Ignoradas")
        table.add_column("Motivo", style="dim")
        table.add_column("Título / URL")
        for s in plan.skipped[:20]:
            table.add_row(s.reason, (s.tab.title or s.tab.url)[:80])
        if len(plan.skipped) > 20:
            table.add_row("...", f"+{len(plan.skipped) - 20} guias ignoradas")
        console.print(table)


def _post_json(url: str) -> dict:
    req = urllib.request.Request(url, data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        console.print(f"[red]Erro HTTP {e.code}:[/red] {body}")
        sys.exit(1)
    except urllib.error.URLError as e:
        console.print(
            f"[red]Não foi possível conectar ao servidor local ({url}).[/red]\n"
            f"Certifique-se de rodar [bold]freetab serve --config config.yaml[/bold] primeiro.\n"
            f"Detalhe: {e.reason}"
        )
        sys.exit(1)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="freetab",
        description="Gerenciamento heurístico de guias do navegador baseado em YAML.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_serve = sub.add_parser("serve", help="Inicia o servidor local para conectar com a extensão")
    p_serve.add_argument("-c", "--config", required=True, help="Caminho do arquivo YAML de configuração")
    p_serve.add_argument("--host", default="127.0.0.1", help="Host (padrão: 127.0.0.1)")
    p_serve.add_argument("--port", type=int, default=8765, help="Porta (padrão: 8765)")

    p_preview = sub.add_parser("preview", help="Dry-run: mostra o que seria agrupado e arquivado")
    p_preview.add_argument("--server", default="http://127.0.0.1:8765", help="URL do servidor local")

    p_apply = sub.add_parser("apply", help="Aplica o plano: arquiva em Markdown, agrupa e fecha guias")
    p_apply.add_argument("--server", default="http://127.0.0.1:8765", help="URL do servidor local")

    p_undo = sub.add_parser("undo", help="Desfaz o último apply (reabre guias, desagrupa e restaura Markdown)")
    p_undo.add_argument("--server", default="http://127.0.0.1:8765", help="URL do servidor local")

    p_redo = sub.add_parser("redo", help="Refaz o último undo")
    p_redo.add_argument("--server", default="http://127.0.0.1:8765", help="URL do servidor local")

    p_validate = sub.add_parser("validate", help="Valida um arquivo YAML de configuração")
    p_validate.add_argument("-c", "--config", required=True, help="Caminho do arquivo YAML")

    p_sim = sub.add_parser("simulate", help="Testa regras offline a partir de um JSON de snapshot")
    p_sim.add_argument("-c", "--config", required=True, help="Caminho do arquivo YAML")
    p_sim.add_argument("-i", "--input", required=True, help="Caminho do JSON com lista de guias")
    p_sim.add_argument("--write-archive", action="store_true", help="Também escreve os arquivos Markdown")

    args = parser.parse_args(argv)

    if args.command == "serve":
        config_path = Path(args.config).resolve()
        load_config(config_path)  # valida antes de subir
        console.print(f"[green]Servidor FreeTab rodando em http://{args.host}:{args.port}[/green]")
        console.print(f"Configuração: [bold]{config_path}[/bold]")
        run_server(config_path, host=args.host, port=args.port)

    elif args.command == "preview":
        data = _post_json(f"{args.server.rstrip('/')}/preview")
        plan = ActionPlan.model_validate(data)
        _print_plan(plan)

    elif args.command == "apply":
        data = _post_json(f"{args.server.rstrip('/')}/apply")
        plan = ActionPlan.model_validate(data["plan"])
        _print_plan(plan)
        files = data.get("archived_files", [])
        if files:
            console.print("[green]Arquivos Markdown atualizados:[/green]")
            for f in files:
                console.print(f"  • {f}")
        console.print("[bold green]Plano aplicado no navegador com sucesso![/bold green]")

    elif args.command == "undo":
        data = _post_json(f"{args.server.rstrip('/')}/undo")
        res = data.get("extension_result", {})
        console.print(
            f"[bold yellow]Undo concluído![/bold yellow] "
            f"Guias desagrupadas: {res.get('ungrouped', 0)}, "
            f"reabertas: {res.get('reopened', 0)}, "
            f"arquivos restaurados: {len(data.get('restored_files', []))}"
        )

    elif args.command == "redo":
        data = _post_json(f"{args.server.rstrip('/')}/redo")
        res = data.get("extension_result", {})
        console.print(
            f"[bold green]Redo concluído![/bold green] "
            f"Guias agrupadas: {res.get('grouped', {}).get('tabs', 0)}, "
            f"fechadas: {res.get('closed', 0)}, "
            f"arquivos atualizados: {len(data.get('archived_files', []))}"
        )

    elif args.command == "validate":
        cfg = load_config(args.config)
        console.print(
            f"[green]Configuração válida![/green] "
            f"{len(cfg.rules)} regra(s), fallback={cfg.fallback.action}"
        )

    elif args.command == "simulate":
        cfg = load_config(args.config)
        raw = json.loads(Path(args.input).read_text(encoding="utf-8"))
        snapshot = BrowserSnapshot.model_validate({"tabs": raw} if isinstance(raw, list) else raw)
        plan = build_action_plan(snapshot, cfg)
        _print_plan(plan)
        if args.write_archive:
            files = archive_plan(plan, cfg.defaults)
            for f in files:
                console.print(f"[green]Arquivo escrito:[/green] {f}")


if __name__ == "__main__":
    main()
