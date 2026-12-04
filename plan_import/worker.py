"""Serial request client for the isolated, reusable inference subprocess."""
import atexit
import base64
import hashlib
import json
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
import threading

from .analysis import ImageAnalysis

ROOT = Path(__file__).resolve().parents[1]


class WorkerError(RuntimeError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def executable():
    default = ROOT / ".venv-cv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    return Path(os.environ.get("ARCHIGEN_CV_PYTHON", default)).resolve()


def readiness():
    weights = Path(os.environ.get("ARCHIGEN_CV_WEIGHTS", ROOT / ".local-review/model_best_val_loss_var.pkl"))
    source = Path(os.environ.get("ARCHIGEN_CV_SOURCE", ROOT / ".local-review/cubicasa5k"))
    return executable().is_file() and weights.is_file() and source.is_dir()


class Worker:
    def __init__(self):
        self.process = None
        self.lock = threading.Lock()
        self.responses = Queue(maxsize=2)
        self.cached = None

    def start(self):
        if not readiness():
            raise WorkerError("inference_unavailable",
                              "Configurez l'environnement CV, les sources et le checkpoint CubiCasa5K.")
        self.responses = Queue(maxsize=2)
        self.process = subprocess.Popen([str(executable()), "-m", "plan_import.inference", "--worker"],
                                        cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        def read(process, responses):
            for line in process.stdout:
                responses.put(line)
            responses.put(None)

        threading.Thread(target=read, args=(self.process, self.responses), daemon=True).start()

    def stop(self):
        if self.process is not None:
            self.process.kill()
            self.process.wait()
            self.process.stdin.close()
            self.process.stdout.close()
            self.process = None

    def ask(self, image):
        if not self.lock.acquire(blocking=False):
            raise WorkerError("inference_busy", "Une image est déjà en cours d'analyse.")
        try:
            fingerprint = hashlib.sha256(image).hexdigest()
            if self.cached is not None and self.cached.image_sha256 == fingerprint:
                return self.cached
            if self.process is None or self.process.poll() is not None:
                self.stop()
                self.start()
            self.process.stdin.write(base64.b64encode(image) + b"\n")
            self.process.stdin.flush()
            response = self.responses.get(timeout=120)
            if response is None:
                raise OSError("Processus arrêté")
            envelope = json.loads(response)
            if "error" in envelope:
                raise WorkerError(envelope["code"], envelope["error"])
            analysis = ImageAnalysis.model_validate(envelope["analysis"])
            if analysis.image_sha256 != fingerprint:
                raise ValueError("L'analyse ne correspond pas à l'image.")
            self.cached = analysis
            return analysis
        except (OSError, Empty, ValueError) as exc:
            self.stop()
            raise WorkerError("inference_unavailable", "Le processus d'inférence a échoué ou dépassé son délai.") from exc
        finally:
            self.lock.release()


worker = Worker()
atexit.register(worker.stop)
