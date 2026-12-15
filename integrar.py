"""Demostración local de generación, verificación del lote y auditoría."""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PRODUCTOR = ROOT / "Protipo-tesis"
LECTOR = ROOT / "OTP-BREAKER" / "OTP-BREAKER" / "src"
AUDITOR = ROOT / "Modulo_Auditoria"


def ejecutar(carpeta, *args):
    proceso = subprocess.run(
        [sys.executable, "-B", "-X", "utf8", *args],
        cwd=carpeta, capture_output=True, text=True, encoding="utf-8",
    )
    if proceso.returncode:
        raise ValueError(proceso.stderr.strip() or f"Error al ejecutar {carpeta.name}")
    return proceso.stdout


def integrar(digitos):
    for archivo in (PRODUCTOR / "main.py", LECTOR / "otp_breaker/audit_manifest.py",
                    AUDITOR / "sms_otp_audit/runner.py"):
        if not archivo.is_file():
            raise ValueError(f"Falta el componente local {archivo}")

    sys.path.insert(0, str(AUDITOR))
    from sms_otp_audit.adapters import from_generator_manifest
    from sms_otp_audit.report import to_markdown
    from sms_otp_audit.runner import audit

    carpeta = Path(tempfile.mkdtemp(prefix="otp-demo-"))
    csv = carpeta / "dataset.csv"
    manifiesto = carpeta / "manifest.json"
    print(f"Carpeta de esta corrida: {carpeta}")

    ejecutar(PRODUCTOR, "main.py", "--count", "100", "--digits", str(digitos),
             "--csv-out", csv, "--manifest-out", manifiesto)
    origen = json.loads(manifiesto.read_text(encoding="utf-8"))
    print(f"1. Protipo-tesis generó {origen['sample_size']} códigos de {origen['token_length']} dígitos.")

    recibido = json.loads(ejecutar(LECTOR, "-m", "otp_breaker.audit_manifest",
                                   "--manifest", manifiesto, "--csv", csv))
    if recibido["status"] != "evidencia_recibida":
        raise ValueError("OTP Breaker rechazó el lote")
    print(f"2. OTP Breaker verificó cantidad, longitud y SHA-256 ({recibido['dataset_sha256'][:12]}...).")

    # El adaptador del auditor puede tomar la longitud de generator_details.
    entrada = from_generator_manifest(origen)
    if entrada["otp"].get("digits") != recibido["token_length"]:
        raise ValueError("La configuración del generador contradice la longitud observada")
    entrada["otp"].update(digits=recibido["token_length"])
    entrada["system"] = f"Laboratorio local · {recibido['declared_algorithm']}"
    datos = [
        f"Protipo-tesis (manifest.json), {recibido['sample_size']} registros",
        f"OTP Breaker (dataset.csv), {recibido['token_length']} dígitos, SHA-256 {recibido['dataset_sha256']}",
    ]
    informe = audit(entrada, meta={"inputs": datos})
    destino = carpeta / "auditoria.md"
    destino.write_text(to_markdown(informe), encoding="utf-8")
    print(f"3. Auditoría completada. Dictamen del laboratorio: {informe['overall']}")
    for control in informe["findings"]:
        if control["status"] != "INCONCLUSIVE":
            print(f"   {control['id']} {control['status']} - {control['title']}")
    print(f"   Sin evidencia suficiente: {informe['summary']['INCONCLUSIVE']} controles.")
    print(f"Informe: {destino}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--digits", type=int, default=4, choices=(4, 6))
    try:
        integrar(parser.parse_args().digits)
    except (OSError, ValueError, KeyError, ImportError) as error:
        sys.exit(f"Integración interrumpida: {error}")
