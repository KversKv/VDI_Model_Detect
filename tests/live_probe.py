import argparse
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import load_config
from vdi_model_detect.core.probe import CAPABILITY_ORDER, OpenAIProbeClient


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model")
    parser.add_argument("--list-only", action="store_true")
    parser.add_argument(
        "--capabilities", nargs="+", choices=CAPABILITY_ORDER, default=CAPABILITY_ORDER
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    config = load_config()
    client = OpenAIProbeClient(
        str(config["base_url"]),
        str(config["api_key"]),
        float(config["timeout"]),
        bool(config["verify_tls"]),
    )
    models = client.list_models()
    logging.info("模型列表：%s", json.dumps([model.id for model in models], ensure_ascii=False))
    if args.list_only:
        return
    if not models:
        raise RuntimeError("模型列表为空")
    model = next((item for item in models if item.id == args.model), None)
    if model is None:
        if args.model:
            raise RuntimeError(f"模型不存在：{args.model}")
        model = models[0]
    result = client.probe_model(model, capabilities=args.capabilities)
    logging.info("探测结果：%s", json.dumps(result.to_dict(), ensure_ascii=False))


if __name__ == "__main__":
    main()
