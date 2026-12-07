import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

LOGIN_URL = "https://diariosm.com.br/assinante/login?redirect=/newflip"
NEWFLIP_URL = "https://diariosm.com.br/assinante/newflip"


def main() -> int:
    user = os.environ.get("DIARIOSM_USER", "").strip()
    password = os.environ.get("DIARIOSM_PASS", "").strip()
    if not user or not password:
        print(
            "Erro: defina as variáveis de ambiente DIARIOSM_USER e DIARIOSM_PASS.",
            file=sys.stderr,
        )
        return 1

    headless = os.environ.get("HEADLESS", "true").lower() != "false"
    output_dir = Path(os.environ.get("OUTPUT_DIR", "downloads"))
    output_dir.mkdir(parents=True, exist_ok=True)
    debug_dir = Path("debug")
    debug_dir.mkdir(parents=True, exist_ok=True)

    today_br = datetime.now(ZoneInfo("America/Sao_Paulo")).strftime("%Y-%m-%d")
    target_pdf = output_dir / f"diariosm_{today_br}.pdf"

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=headless,
            args=["--disable-blink-features=AutomationControlled"],
        )
        context = browser.new_context(
            accept_downloads=True,
            locale="pt-BR",
            timezone_id="America/Sao_Paulo",
            viewport={"width": 1366, "height": 900},
        )
        page = context.new_page()

        try:
            print(f"Acessando {LOGIN_URL} ...")
            page.goto(LOGIN_URL, wait_until="networkidle", timeout=60000)

            # Localiza os campos da aba "JÁ POSSUO CADASTRO"
            user_input = page.locator(
                'input[placeholder*="E-mail"], input[placeholder*="CPF"], input[type="email"]'
            ).first
            pass_input = page.locator('input[type="password"]').first

            user_input.wait_for(state="visible", timeout=20000)
            user_input.click()
            user_input.fill(user)
            user_input.dispatch_event("input")
            user_input.dispatch_event("change")

            pass_input.click()
            pass_input.fill(password)
            pass_input.dispatch_event("input")
            pass_input.dispatch_event("change")

            login_btn = page.get_by_role("button", name="ENTRAR").first
            login_btn.wait_for(state="visible", timeout=10000)

            # Aguarda o botão ficar habilitado caso haja validação reativa
            page.wait_for_function(
                """() => {
                    const btns = Array.from(document.querySelectorAll('button'));
                    const entrar = btns.find(b => b.innerText.trim().toUpperCase().includes('ENTRAR'));
                    return entrar && !entrar.disabled;
                }""",
                timeout=15000,
            )
            login_btn.click()

            # Aguarda redirecionamento para /newflip
            page.wait_for_url("**/newflip**", timeout=30000)
            page.wait_for_load_state("networkidle", timeout=30000)
            print(f"Login realizado. URL atual: {page.url}")

            # Garante que a mensagem de login não está mais presente
            if page.locator("text=Efetue login para acessar as edições").is_visible():
                raise RuntimeError("A sessão não foi autenticada após o envio do formulário.")

            # Procura o primeiro link/botão de PDF na listagem de edições
            # Ajuste este seletor caso o portal use outra classe/atributo após o login.
            pdf_trigger = page.locator(
                'a[href*=".pdf"], a[href*="pdf" i], button[title*="PDF" i], a[title*="PDF" i], [class*="pdf" i]'
            ).first
            pdf_trigger.wait_for(state="visible", timeout=20000)

            # Tenta capturar como download direto ou nova aba com PDF
            try:
                with page.expect_download(timeout=30000) as download_info:
                    pdf_trigger.click()
                download = download_info.value
                download.save_as(target_pdf)
                print(f"PDF salvo com sucesso em: {target_pdf}")
            except PlaywrightTimeoutError:
                # Caso o clique abra o PDF em uma nova aba ou URL direta
                href = pdf_trigger.get_attribute("href")
                if href:
                    pdf_url = href if href.startswith("http") else f"https://diariosm.com.br{href}"
                    response = context.request.get(pdf_url, timeout=60000)
                    if not response.ok:
                        raise RuntimeError(f"Falha ao baixar {pdf_url}: HTTP {response.status}")
                    target_pdf.write_bytes(response.body())
                    print(f"PDF baixado via requisição autenticada em: {target_pdf}")
                else:
                    raise RuntimeError(
                        "Clique no botão de PDF não iniciou download nem possui atributo href."
                    )

            return 0

        except Exception as exc:
            print(f"Erro durante a execução: {exc}", file=sys.stderr)
            page.screenshot(path=str(debug_dir / "error_screenshot.png"), full_page=True)
            (debug_dir / "page_dump.html").write_text(page.content(), encoding="utf-8")
            return 1
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())