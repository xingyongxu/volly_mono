#!/usr/bin/env python3
import argparse
import os
import shutil
import struct
import sys


def read_data(filename):
    with open(filename, "rb") as f:
        return f.read()


def struct_pack_string(string, max_len):
    encoded = string.encode("utf-8")
    if len(encoded) > max_len:
        raise ValueError(f"string too long: {string}")
    return encoded + (b"\x00" * (max_len - len(encoded)))


def pack_models(model_path, out_file="srmodels.bin"):
    models = {}
    file_num = 0
    for root, dirs, _ in os.walk(model_path):
        for model_name in dirs:
            model_dir = os.path.join(root, model_name)
            model_files = {}
            for _, _, files in os.walk(model_dir):
                for file_name in files:
                    file_num += 1
                    file_path = os.path.join(model_dir, file_name)
                    model_files[file_name] = read_data(file_path)
            if model_files:
                models[model_name] = model_files
    model_num = len(models)
    header_len = 4 + model_num * (32 + 4) + file_num * (32 + 4 + 4)
    out_bin = struct.pack("I", model_num)
    data_bin = b""
    for model_name, model_files in models.items():
        model_bin = struct_pack_string(model_name, 32)
        model_bin += struct.pack("I", len(model_files))
        for file_name, file_data in model_files.items():
            model_bin += struct_pack_string(file_name, 32)
            model_bin += struct.pack("I", header_len + len(data_bin))
            model_bin += struct.pack("I", len(file_data))
            data_bin += file_data
        out_bin += model_bin
    out_bin += data_bin
    out_path = os.path.join(model_path, out_file)
    with open(out_path, "wb") as f:
        f.write(out_bin)
    return out_path


def copy_model(src_root, relative_dir, out_dir, required):
    src = os.path.join(src_root, relative_dir)
    if not os.path.isdir(src):
        if required:
            raise FileNotFoundError(f"required model missing: {src}")
        return None
    dst = os.path.join(out_dir, os.path.basename(relative_dir))
    if os.path.exists(dst):
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    return dst


def pick_first_existing(src_root, candidates):
    for relative_dir in candidates:
        if os.path.isdir(os.path.join(src_root, relative_dir)):
            return relative_dir
    return None


def main():
    parser = argparse.ArgumentParser(description="Build srmodels.bin for edge_volly")
    parser.add_argument("--esp_sr_model_path", required=True, help="managed_components/espressif__esp-sr/model")
    parser.add_argument("--output_dir", required=True, help="directory to place srmodels.bin")
    args = parser.parse_args()

    esp_sr_model_path = os.path.abspath(args.esp_sr_model_path)
    output_dir = os.path.abspath(args.output_dir)
    if not os.path.isdir(esp_sr_model_path):
        raise FileNotFoundError(f"esp-sr model path not found: {esp_sr_model_path}")

    if os.path.exists(output_dir):
        shutil.rmtree(output_dir)
    os.makedirs(output_dir, exist_ok=True)
    staging_dir = os.path.join(output_dir, "_models")
    os.makedirs(staging_dir, exist_ok=True)

    selected = []

    # MultiNet Chinese / English: mn7/mn6 exceed PSRAM capacity, use mn5q8 (INT8 quantized).
    mn_cn = pick_first_existing(esp_sr_model_path, [
        os.path.join("multinet_model", "mn5q8_cn"),
        os.path.join("multinet_model", "mn4q8_cn"),
        os.path.join("multinet_model", "mn4_cn"),
        os.path.join("multinet_model", "mn3_cn"),
    ])
    mn_en = pick_first_existing(esp_sr_model_path, [
        os.path.join("multinet_model", "mn5q8_en"),
    ])
    wn_cn = pick_first_existing(esp_sr_model_path, [
        os.path.join("wakenet_model", "wn9_nihaoxiaozhi_tts"),
        os.path.join("wakenet_model", "wn9s_nihaoxiaozhi"),
    ])

    for model in [mn_cn, mn_en, wn_cn]:
        if model is not None:
            selected.append(copy_model(esp_sr_model_path, model, staging_dir, required=False))

    # Some MultiNet variants need fst.
    fst_dir = os.path.join("multinet_model", "fst")
    if any(name in (mn_cn or "") or name in (mn_en or "") for name in ("mn6_", "mn7_")):
        copied = copy_model(esp_sr_model_path, fst_dir, staging_dir, required=True)
        selected.append(copied)

    selected = [path for path in selected if path is not None]
    if not selected:
        raise RuntimeError("no supported esp-sr models found to package")

    temp_srmodels_path = pack_models(staging_dir, "srmodels.bin")
    srmodels_path = os.path.join(output_dir, "srmodels.bin")
    shutil.move(temp_srmodels_path, srmodels_path)
    shutil.rmtree(staging_dir)
    print("Selected models:")
    for path in selected:
        print(f"  - {os.path.basename(path)}")
    print(f"Generated {srmodels_path}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
