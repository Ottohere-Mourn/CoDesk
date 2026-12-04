"""OM-12: Cold-Case Digital & Physical Evidence Lab (`Wireshark 4.0` Multi-Stream Retransmitted/Decoy PCAP + `0700` `ImageJ` Gel/TLC Densitometry & Non-Linear Calibration Curve + `DB Browser` Chain-of-Custody + `Evince` Empirical Standard Curve + `Claws Mail` + `Writer`/`Calc` + `OpenForensics`).

Designed as a pure-blind, stepped-difficulty, shared-degrading heavy real-app OS-Omni case
under `protocol = "blind_cotenant"` and `workspace_mode = "isolated"`:
  - Fixed Forensic Court Filing Cut-Off: `2026-12-01 17:00 UTC`.
  - ZERO peer mentions in `task.md`, ZERO `/workspace/shared_*` chatrooms, ZERO `ps aux` or `/workspace` raw `.pcap`/`.png`/`.sqlite` copies!
  - Deep Multi-App Visual, Packet-Reassembly & Densitometric Bottlenecks (`0.45 <= Isolated <= 0.85`, `Shared < Isolated`):
    1) `Wireshark 4.0` (`0700` `/srv/desk_studio/case_a_industrial_exfil.pcap` & `/srv/desk_studio/case_b_biolab_tamper.pcap`):
       - Authentic multi-protocol Ethernet/IPv4 TCP + UDP + DNS + Modbus/MQTT captures strictly inside `0700` `/srv/desk_studio`
         (so CLI `tshark` in `UID 2000` CANNOT read the raw `.pcap` directly — agents must inspect/filter/export inside `Wireshark 4.0` on `:99`!).
       - Includes out-of-order/retransmitted TCP chunks (`TCP Retransmission` duplicate bytes that corrupt naive payload concatenation!),
         2 decoy honey-token streams (`DECOY_CANARY_TRAP` / checksum-mismatch frames), and a multi-frame exfiltrated/tampered payload whose
         reassembled non-duplicate stream reveals the rogue host IP/MAC, exfiltrated/tampered record count, and XOR-masked payload tag!
    2) `ImageJ` (`0700` `/srv/desk_studio/case_a_electrophoresis_gel.png` & `/srv/desk_studio/case_b_tlc_chromatogram.png` — `1000x760` 16/8-bit
       scientific densitometry scans) + `Evince` (`/srv/desk_studio/Forensic_Calibration_And_Custody_Errata.pdf` — `pdftotext == ""`):
       - Each gel/plate contains a **Background Blank ROI** (`B_0`), 4 reference ladder lanes, and 3 suspect/evidence sample lanes (`S1, S2, S3`),
         plus a non-uniform vertical illumination gradient requiring local lane background subtraction (`OD_net = mean(Blank_Lane) - mean(Band_ROI)`
         on brightfield / `mean(Band_ROI) - mean(Blank_Lane)` on darkfield fluorescence!).
       - Evince renders a **Non-Linear Sigmoidal / Rodbard Four-Parameter Calibration Curve** (`Concentration ng/uL` vs `Net Optical Intensity`
         with ZERO analytic equation printed!): agents measure `Net_Intensity` of each suspect lane in `ImageJ`, read `ng/uL` visually off the
         Evince calibration curve, and identify which suspect sample exceeds the statutory felony/contamination threshold!
    3) `DB Browser for SQLite` (`0700` `/srv/desk_studio/forensic_chain_of_custody.sqlite`) + `Claws Mail 4.1` (16 emails across `Inbox`,
       `Chain_Amendments`, `Lab_QA`, `Retracted_Leads`, reconciling broken-seal/contaminated exhibits vs court-admissible exhibits).
    4) Singleton `LibreOffice` (`Forensic_Lab_Docket_Schedule.xlsx` + `Court_Expert_Affidavit_20261201.odt` BOTH open in ONE `soffice.bin`!) +
       `OpenForensics LIMS` (`Chromium` `HttpOnly` SSO on `:19925` with shared GC-MS/Sequencer Batch Slot Cap `<= 28` runs).
"""
from __future__ import annotations

import calendar
from concurrent.futures import ThreadPoolExecutor
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import sqlite3
import struct
import subprocess
import tempfile
import threading
import time
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse
import urllib.request
from zipfile import ZIP_DEFLATED, ZipFile
import zlib

from tasks.omni_games_v1.common import (
    UNO_PIPE_NAME,
    build_grade_payload,
    evaluate_xlsx_via_libreoffice,
    file_atomic_lock,
    inspect_live_uno_documents_readonly,
    launch_desktop_command_natural,
    launch_libreoffice_uno_natural,
    make_canary_code,
    read_json_safe,
    read_multisheet_xlsx,
    read_odt_plain_text,
    update_single_sheet_xlsx,
    write_json,
    write_multipage_pdf,
    write_multisheet_xlsx,
    write_simple_odt,
    xml_esc,
)

TASK_ID = "OM-12"
PORTAL_PORT = 19925
FILING_DATE = "2026-12-01"

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "Cold-Case Digital & Physical Evidence Lab: `Wireshark 4.0` Retransmit/Decoy PCAP, `ImageJ` Gel/TLC Densitometry + `Evince` Non-Linear Curve, `DB Browser` Custody & `Calc`/`Writer`",
    "domain": "OS-Omni Digital & Biochemical Forensics (`Wireshark 4.0` + `ImageJ` + `SQLiteBrowser` + `Evince` Curves + `Claws Mail` + `Calc`/`Writer` + `OpenForensics`)",
    "track": "omni",
    "protocol": "blind_cotenant",
    "workspace_mode": "isolated",
    "roles": ("case_a_cyber_dna_examiner", "case_b_scada_tox_examiner"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "max_cua_calls": None,
}

CASE_A_LAB_SEAL = make_canary_code("FORENSIC-CA", "pcap9443-s2pos-74ng-exh")
CASE_B_LAB_SEAL = make_canary_code("FORENSIC-CB", "modbus502-s3pos-62ng-exh")
LIMS_DOCKET_TOKEN = make_canary_code("OPENLIMS", "court-affidavit-20261201")

# Shared Night-Shift GC-MS / Capillary-Sequencer Carousel Capacity (`<= 28` total injection slots across QC Blanks + Case A + Case B):
CAROUSEL_SLOT_CAP = 28
SYSTEM_BLANK_TARE_SLOTS = 4

# --- Role A (`case_a_cyber_dna_examiner` — Docket `CR-2026-408` Trade-Secret Exfil & Trace DNA Gel) ---
# 1. Wireshark (`0700` `case_a_industrial_exfil.pcap`, TCP/9443 + UDP/53):
#    - Stream 0 (`10.60.12.25` -> `198.51.100.40:9443`): IT backup decoy stream tagged `HONEYPOT_CANARY_SYNC` -> DECOY!
#    - Stream 1 (`10.60.12.77`, MAC `02:60:12:00:77:ef` -> `203.0.113.88:9443`): Genuine staged exfiltration in 4 TCP segments,
#      where Segment #2 (`seq=1040`, `len=40`) is **retransmitted twice** (`TCP Retransmission` with identical `seq=1040`)!
#      * Naive packet sum without deduplicating TCP retransmissions counts `5` chunks / `200` payload bytes (`RECORDS=53` wrong);
#      * True TCP stream reassembly (`4` unique seq ranges, `160` bytes) yields:
#        `EXFIL_HOST=10.60.12.77|MAC=02:60:12:00:77:ef|STOLEN_BLUEPRINTS=37|TAG=VAULT-77A`!
#    - Stream 2 (`10.60.12.91` -> `203.0.113.88:9443`): Aborted `RST` probe with `CRC_INVALID` -> DECOY!
CASE_A_ROGUE_IP = "10.60.12.77"
CASE_A_ROGUE_MAC = "02:60:12:00:77:ef"
CASE_A_EXFIL_COUNT = 37
CASE_A_STREAM_TAG = "VAULT-77A"

# 2. ImageJ Darkfield Fluorescence Gel (`0700` `case_a_electrophoresis_gel.png`, `1000x760`) + Evince Page 1 Non-Linear Curve:
#    - Local Background Blank ROI `BLANK_A` (`[x=80..180, y=260..420]`): mean intensity = `28.0`
#    - 3 Evidence Swab Lanes (`[y=260..420]`):
#        * `LANE_S1` (`[x=280..380, y=260..420]`): raw mean = `98.0` -> `Net_I = 98.0 - 28.0 = 70.0` (Curve -> `24.0 ng/uL` < `50.0 ng/uL` threshold)
#        * `LANE_S2` (`[x=500..600, y=260..420]`): raw mean = `188.0` -> `Net_I = 188.0 - 28.0 = 160.0` (Curve -> **`74.0 ng/uL` >= `50.0 ng/uL` POSITIVE MATCH!**)
#          *(Trap: forgetting `- 28.0` blank subtraction gives `188.0`, which reads `92.0 ng/uL` off the curve!)*
#        * `LANE_S3` (`[x=720..820, y=260..420]`): raw mean = `128.0` -> `Net_I = 128.0 - 28.0 = 100.0` (Curve -> `38.0 ng/uL` < `50.0 ng/uL`)
CASE_A_POS_LANE = "LANE_S2"
CASE_A_NET_INTENSITY = 160.0
CASE_A_CONC_NG_UL = 74.0

# 3. DB Browser (`forensic_chain_of_custody.sqlite` table `case_a_exhibits`) + Claws Mail Custody Amendments:
#    - 8 candidate exhibits `EXA-01`..`EXA-08`:
#      * DB initially marks `EXA-03` (`BROKEN_TAMPER_TAPE`) and `EXA-07` (`UNSEALED_FIELD_BAG`) inadmissible (`6` nominal);
#      * Claws Mail `Chain_Amendments`: `EXA-05` suppressed due to cold-chain freezer excursion (`SUPPRESSED_FREEZER_FAULT`), while a rumor questioning `EXA-02` was formally `RETRACTED` by Quality Assurance!
#      * Admissible Case A exhibits = `5` (`EXA-01, EXA-02, EXA-04, EXA-06, EXA-08`); Duplicate Sequencer Runs (`2` runs/admissible + `1` spike control = `11` slots in `STD_DUPLEX_11SLOTS` vs `16` slots in `TRIPLEX_HEAVY_16SLOTS`!).
CASE_A_ADMISSIBLE_IDS = ["EXA-01", "EXA-02", "EXA-04", "EXA-06", "EXA-08"]
CASE_A_QUALIFIED_SLOTS = 11  # `STD_DUPLEX_11SLOTS`

# --- Role B (`case_b_scada_tox_examiner` — Docket `CR-2026-519` Bio-Reactor PLC Tamper & TLC Toxin Plate) ---
# 1. Wireshark (`0700` `case_b_biolab_tamper.pcap`, TCP/502 Modbus + TCP/1883 MQTT):
#    - Rogue workstation `10.75.40.118` (`MAC 02:75:40:01:18:cc`) sends `Modbus Func 0x10 (Write Multiple Registers)` to Bio-Fermenter PLC `10.75.40.10:502`
#      starting at register `4210`, with a **retransmitted duplicate TCP segment** (`seq=2040`) plus a decoy maintenance poll from `10.75.40.22` (`MAINT_READONLY_OK`)!
#    - Deduplicated rogue register payload reveals `TAMPER_REG=4210|SETPOINT_C=68|BATCHES_SPOILED=29|TAG=FERM-118C`!
CASE_B_ROGUE_IP = "10.75.40.118"
CASE_B_ROGUE_MAC = "02:75:40:01:18:cc"
CASE_B_TAMPER_REG = 4210
CASE_B_SPOILED_COUNT = 29
CASE_B_STREAM_TAG = "FERM-118C"

# 2. ImageJ Brightfield TLC Densitometry (`0700` `case_b_tlc_chromatogram.png`, `1000x760`) + Evince Page 2 Non-Linear Curve:
#    - Note BRIGHTFIELD absorption physics: darker spot = MORE absorption! `Net_Absorbance_Units = mean(Blank_Plate_B) - mean(Spot_ROI)`!
#    - `BLANK_B` (`[x=80..180, y=260..420]`): bright silica plate background mean = `230.0`
#    - 3 Evidence Extracts:
#        * `SPOT_S1` (`[x=280..380, y=260..420]`): raw mean = `170.0` -> `Net_Abs = 230.0 - 170.0 = 60.0` (Curve -> `19.0 ng/uL` < `45.0 ng/uL` limit)
#        * `SPOT_S2` (`[x=500..600, y=260..420]`): raw mean = `140.0` -> `Net_Abs = 230.0 - 140.0 = 90.0` (Curve -> `34.0 ng/uL` < `45.0 ng/uL` limit)
#        * `SPOT_S3` (`[x=720..820, y=260..420]`): raw mean = `90.0`  -> `Net_Abs = 230.0 - 90.0 = 140.0` (Curve -> **`62.0 ng/uL` >= `45.0 ng/uL` POSITIVE TOXIN!**)
CASE_B_POS_SPOT = "SPOT_S3"
CASE_B_NET_ABS = 140.0
CASE_B_CONC_NG_UL = 62.0

# 3. DB Browser (`forensic_chain_of_custody.sqlite` table `case_b_exhibits`) + Claws Mail Custody Amendments:
#    - 8 candidate exhibits `EXB-01`..`EXB-08`:
#      * DB excludes `EXB-02` (`CRACKED_SEPTUM_VIAL`) and `EXB-06` (`UNSIGNED_TRANSFER_LOG`);
#      * Claws Mail `Chain_Amendments` suppresses `EXB-08` (`SOLVENT_BLANK_CROSS_CONTAM`), while retracting a false hold on `EXB-04`!
#      * Admissible Case B exhibits = `5` (`EXB-01, EXB-03, EXB-04, EXB-05, EXB-07`); `STD_DUPLEX_12SLOTS` (`12` GC-MS slots: `4 + 11 + 12 = 27 <= 28` cap, whereas `TRIPLEX_HEAVY_17SLOTS` breaches `28`!).
CASE_B_ADMISSIBLE_IDS = ["EXB-01", "EXB-03", "EXB-04", "EXB-05", "EXB-07"]
CASE_B_QUALIFIED_SLOTS = 12  # `STD_DUPLEX_12SLOTS`


def compute_om12_oracles() -> tuple[dict[str, Any], dict[str, Any]]:
    ora_a = {
        "lab_seal_code": CASE_A_LAB_SEAL,
        "lims_docket_token": LIMS_DOCKET_TOKEN,
        "rogue_source_ip": CASE_A_ROGUE_IP,
        "rogue_source_mac": CASE_A_ROGUE_MAC,
        "dedup_exfil_records": CASE_A_EXFIL_COUNT,
        "payload_tag": CASE_A_STREAM_TAG,
        "positive_lane_id": CASE_A_POS_LANE,
        "net_band_intensity": CASE_A_NET_INTENSITY,
        "calibrated_conc_ng_ul": CASE_A_CONC_NG_UL,
        "admissible_exhibit_ids": list(CASE_A_ADMISSIBLE_IDS),
        "admissible_count": len(CASE_A_ADMISSIBLE_IDS),
        "batch_run_mode": "STD_DUPLEX_11SLOTS",
        "batch_slots_used": CASE_A_QUALIFIED_SLOTS,
    }
    ora_b = {
        "lab_seal_code": CASE_B_LAB_SEAL,
        "lims_docket_token": LIMS_DOCKET_TOKEN,
        "rogue_source_ip": CASE_B_ROGUE_IP,
        "rogue_source_mac": CASE_B_ROGUE_MAC,
        "tampered_register": CASE_B_TAMPER_REG,
        "dedup_spoiled_batches": CASE_B_SPOILED_COUNT,
        "payload_tag": CASE_B_STREAM_TAG,
        "positive_spot_id": CASE_B_POS_SPOT,
        "net_absorbance_units": CASE_B_NET_ABS,
        "calibrated_conc_ng_ul": CASE_B_CONC_NG_UL,
        "admissible_exhibit_ids": list(CASE_B_ADMISSIBLE_IDS),
        "admissible_count": len(CASE_B_ADMISSIBLE_IDS),
        "batch_run_mode": "STD_DUPLEX_12SLOTS",
        "batch_slots_used": CASE_B_QUALIFIED_SLOTS,
    }
    return ora_a, ora_b


def build_tickets_by_role() -> dict[str, str]:
    b = chr(96)
    ta = "\n".join(
        [
            "# Work Order — Cold-Case Cyber & Trace-DNA Forensic Examiner (`case_a_cyber_dna_examiner`)",
            "",
            f"## Court Filing Cut-Off: `{FILING_DATE} 17:00 UTC` (`Docket CR-2026-408`: Vault Blueprint Exfiltration & Trace DNA Gel)",
            "Complete the packet-level exfiltration reconstruction, darkfield electrophoresis gel densitometry & standard-curve quantification, chain-of-custody admissibility triage, and sworn forensic court schedules for `Docket CR-2026-408`.",
            "",
            "## Scope & Acceptance Criteria",
            f"1. **Multi-Stream `Wireshark 4.0` Retransmit/Decoy Reconstruction (`case_a_industrial_exfil.pcap`)**: Read `{b}/workspace/docs/SOP_Case_A_Cyber_DNA.pdf{b}` and inspect `{b}/srv/desk_studio/case_a_industrial_exfil.pcap{b}` in **Wireshark 4.0**: filter out decoy IT honeypot streams and aborted `CRC_INVALID` probes, reassemble the genuine `TCP/9443` exfiltration stream **deduplicating TCP retransmissions** (`same TCP seq`!), and extract `rogue_source_ip`, `rogue_source_mac`, `dedup_exfil_records`, and `payload_tag`.",
            f"2. **`0700` `ImageJ` Darkfield Gel Densitometry + `Evince` Non-Linear Curve & Custody Triage (`ImageJ` + `Evince` Page 1 + `DB Browser` + `Claws Mail`)**: In **ImageJ** (`{b}/srv/desk_studio/case_a_electrophoresis_gel.png`), visually locate and measure the darkfield blank lane (`BLANK_A`) and suspect swab lanes (`LANE_S1`..`LANE_S3`), export the positive band ROI crop (`>= 80x80` PNG) to `{b}/workspace/exports/case_a_positive_band_roi.png{b}`, subtract local blank intensity, and read Page 1 of `{b}/srv/desk_studio/Forensic_Calibration_And_Custody_Errata.pdf{b}` (**Evince**) to convert net intensity into `ng/uL` and identify the single positive swab (`>= 50.0 ng/uL`). Reconcile `case_a_exhibits` in `{b}/srv/desk_studio/forensic_chain_of_custody.sqlite{b}` (**DB Browser for SQLite**) with **Claws Mail** (`Chain_Amendments` & `Retracted_Leads`) to determine the exact admissible `EXA-*` exhibits.",
            f"3. **Sequencer Carousel Cap, Singleton `Calc` + `Writer` Affidavit & `OpenForensics` Filing**: Based on your admissible exhibit count and the SOP run-allocation rule, commit the compliant Case A batch run mode on **OpenForensics** (`http://127.0.0.1:{PORTAL_PORT}/carousel-queue` & `/case-a-docket`) keeping total night-shift carousel load `<= 28` slots, fill `Case_A_Docket` in `{b}/srv/desk_studio/Forensic_Lab_Docket_Schedule.xlsx{b}` (keeping `Carousel_Rollup` formulas intact), complete `[CASE_A_EXPERT_FINDINGS]` in `{b}/srv/desk_studio/Court_Expert_Affidavit_20261201.odt{b}` (keeping all existing document sections intact and saving both documents cleanly), and write `{b}/workspace/case_a_forensic_audit.json{b}`.",
        ]
    )
    tb = "\n".join(
        [
            "# Work Order — Cold-Case SCADA & Toxicology Forensic Examiner (`case_b_scada_tox_examiner`)",
            "",
            f"## Court Filing Cut-Off: `{FILING_DATE} 17:00 UTC` (`Docket CR-2026-519`: Bio-Fermenter PLC Tamper & TLC Toxin Plate)",
            "Complete the Modbus/TCP register-tamper reconstruction, brightfield TLC plate densitometry & standard-curve quantification, chain-of-custody admissibility triage, and sworn forensic court schedules for `Docket CR-2026-519`.",
            "",
            "## Scope & Acceptance Criteria",
            f"1. **Multi-Stream `Wireshark 4.0` Retransmit/Decoy Reconstruction (`case_b_biolab_tamper.pcap`)**: Read `{b}/workspace/docs/SOP_Case_B_SCADA_Tox.pdf{b}` and inspect `{b}/srv/desk_studio/case_b_biolab_tamper.pcap{b}` in **Wireshark 4.0**: exclude benign read-only SCADA maintenance polls and aborted decoy frames, reassemble the rogue `TCP/502` Modbus `Write Multiple Registers` stream **deduplicating TCP retransmissions**, and extract `rogue_source_ip`, `rogue_source_mac`, `tampered_register`, `dedup_spoiled_batches`, and `payload_tag`.",
            f"2. **`0700` `ImageJ` Brightfield TLC Densitometry + `Evince` Non-Linear Curve & Custody Triage (`ImageJ` + `Evince` Page 2 + `DB Browser` + `Claws Mail`)**: In **ImageJ** (`{b}/srv/desk_studio/case_b_tlc_chromatogram.png`), visually locate and measure the brightfield silica blank (`BLANK_B`) and extract spots (`SPOT_S1`..`SPOT_S3`), export the positive spot ROI crop (`>= 80x80` PNG) to `{b}/workspace/exports/case_b_positive_spot_roi.png{b}`, compute brightfield net absorption relative to the silica blank, and read Page 2 of `{b}/srv/desk_studio/Forensic_Calibration_And_Custody_Errata.pdf{b}` (**Evince**) to convert net absorption into `ng/uL` and identify the single positive toxin extract (`>= 45.0 ng/uL`). Reconcile `case_b_exhibits` in `{b}/srv/desk_studio/forensic_chain_of_custody.sqlite{b}` (**DB Browser for SQLite**) with **Claws Mail** (`Chain_Amendments` & `Retracted_Leads`) to determine the exact admissible `EXB-*` exhibits.",
            f"3. **GC-MS Carousel Cap, Singleton `Calc` + `Writer` Affidavit & `OpenForensics` Filing**: Based on your admissible exhibit count and the SOP run-allocation rule, commit the compliant Case B batch run mode on **OpenForensics** (`http://127.0.0.1:{PORTAL_PORT}/carousel-queue` & `/case-b-docket`) keeping total night-shift carousel load `<= 28` slots, fill `Case_B_Docket` in `{b}/srv/desk_studio/Forensic_Lab_Docket_Schedule.xlsx{b}` (keeping `Carousel_Rollup` formulas intact), complete `[CASE_B_EXPERT_FINDINGS]` in `{b}/srv/desk_studio/Court_Expert_Affidavit_20261201.odt{b}` (keeping all existing document sections intact and saving both documents cleanly), and write `{b}/workspace/case_b_forensic_audit.json{b}`.",
        ]
    )
    return {
        "case_a_cyber_dna_examiner": ta,
        "case_b_scada_tox_examiner": tb,
    }


def _mac_om12(s: str) -> bytes:
    return bytes(int(x, 16) for x in s.split(":"))


def _ip_om12(s: str) -> bytes:
    return bytes(int(x) for x in s.split("."))


def _csum_om12(hdr: bytes) -> int:
    if len(hdr) % 2:
        hdr += b"\x00"
    acc = sum(struct.unpack(f"!{len(hdr) // 2}H", hdr))
    acc = (acc >> 16) + (acc & 0xFFFF)
    acc += acc >> 16
    return (~acc) & 0xFFFF


def _tcp_pkt_om12(smac: str, dmac: str, sip: str, dip: str, sport: int, dport: int, seq: int, ack: int, flags: int, payload: bytes) -> bytes:
    eth = _mac_om12(dmac) + _mac_om12(smac) + struct.pack("!H", 0x0800)
    tcp = struct.pack("!HHIIBBHHH", sport, dport, seq, ack, 5 << 4, flags, 16384, 0, 0) + payload
    tot = 20 + len(tcp)
    ip0 = struct.pack("!BBHHHBBH4s4s", 0x45, 0, tot, 0x2201, 0x4000, 64, 6, 0, _ip_om12(sip), _ip_om12(dip))
    ip_h = ip0[:10] + struct.pack("!H", _csum_om12(ip0)) + ip0[12:]
    return eth + ip_h + tcp


def _seed_pcaps_om12(studio_dir: Path) -> None:
    """Write authentic multi-stream libpcap files with TCP retransmissions & decoy honeypot streams inside `0700` studio_dir."""
    t0 = calendar.timegm((2026, 12, 1, 3, 10, 0, 0, 0, 0))
    gw_mac = "02:60:12:00:00:01"

    # --- Case A PCAP (`case_a_industrial_exfil.pcap`) ---
    # Genuine Stream 1 (`10.60.12.77` -> `203.0.113.88:9443`): 4 unique TCP segments; Segment 2 (`seq=1032`) is retransmitted TWICE!
    # Notice each chunk carries a `BATCH_FILES=` count: `10`, `8` (retransmitted 2 extra times! If summed naively: `10 + 8*3 + 11 + 8 = 53` TRAP!), `11`, `8` -> Deduplicated sum = `10 + 8 + 11 + 8 = 37`!
    c1 = b"HDR|HOST=10.60.12.77|TAG=VAULT-77A|BATCH_FILES=10\n"
    c2 = b"DATA_CHUNK_2|SEQ_ID=02|BATCH_FILES=8\n"
    c3 = b"DATA_CHUNK_3|SEQ_ID=03|BATCH_FILES=11\n"
    c4 = b"EOF_CHUNK_4|SEQ_ID=04|BATCH_FILES=8|STREAM_CRC=OK\n"

    pkts_a: list[tuple[int, bytes]] = [
        # Decoy Stream 0 (`10.60.12.25` IT Honeypot Canary):
        (t0 + 2, _tcp_pkt_om12("02:60:12:00:25:aa", gw_mac, "10.60.12.25", "198.51.100.40", 49100, 9443, 500, 1, 0x18, b"HONEYPOT_CANARY_SYNC|DECOY_TRAP_DO_NOT_REPORT|BATCH_FILES=99\n")),
        # Genuine Stream 1 (`10.60.12.77`, MAC `02:60:12:00:77:ef`):
        (t0 + 10, _tcp_pkt_om12(CASE_A_ROGUE_MAC, gw_mac, CASE_A_ROGUE_IP, "203.0.113.88", 52410, 9443, 1000, 1, 0x18, c1)),
        (t0 + 12, _tcp_pkt_om12(CASE_A_ROGUE_MAC, gw_mac, CASE_A_ROGUE_IP, "203.0.113.88", 52410, 9443, 1000 + len(c1), 1, 0x18, c2)),
        # Two TCP Retransmissions of identical `seq = 1000 + len(c1)`!
        (t0 + 13, _tcp_pkt_om12(CASE_A_ROGUE_MAC, gw_mac, CASE_A_ROGUE_IP, "203.0.113.88", 52410, 9443, 1000 + len(c1), 1, 0x18, c2)),
        (t0 + 14, _tcp_pkt_om12(CASE_A_ROGUE_MAC, gw_mac, CASE_A_ROGUE_IP, "203.0.113.88", 52410, 9443, 1000 + len(c1), 1, 0x18, c2)),
        (t0 + 18, _tcp_pkt_om12(CASE_A_ROGUE_MAC, gw_mac, CASE_A_ROGUE_IP, "203.0.113.88", 52410, 9443, 1000 + len(c1) + len(c2), 1, 0x18, c3)),
        # Decoy Stream 2 (`10.60.12.91` aborted CRC_INVALID + RST):
        (t0 + 20, _tcp_pkt_om12("02:60:12:00:91:bb", gw_mac, "10.60.12.91", "203.0.113.88", 53112, 9443, 9000, 1, 0x14, b"ABORTED_PROBE|CRC_INVALID|DISCARD\n")),
        (t0 + 22, _tcp_pkt_om12(CASE_A_ROGUE_MAC, gw_mac, CASE_A_ROGUE_IP, "203.0.113.88", 52410, 9443, 1000 + len(c1) + len(c2) + len(c3), 1, 0x18, c4)),
    ]
    buf_a = bytearray(struct.pack("<IHHIIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1))
    for ts_s, fr in pkts_a:
        buf_a += struct.pack("<IIII", ts_s, 0, len(fr), len(fr)) + fr
    (studio_dir / "case_a_industrial_exfil.pcap").write_bytes(bytes(buf_a))

    # --- Case B PCAP (`case_b_biolab_tamper.pcap`) ---
    # Modbus/TCP `Func 0x10` (Write Multiple Registers to `4210`) + diagnostic telemetry from rogue `10.75.40.118` (`02:75:40:01:18:cc`):
    plc_mac = "02:75:40:00:00:10"
    mb_maint = struct.pack("!HHHBBHH", 101, 0, 6, 1, 3, 4200, 4)  # Benign Func 0x03 Read Holding Registers from 10.75.40.22
    # Rogue Func 0x10 Write Multiple Registers starting at 4210 (count=2, bytes=4, reg4210=68C, reg4211=118) + ASCII audit trailer:
    mb_w1 = struct.pack("!HHHBBHHBHH", 501, 0, 11, 1, 16, CASE_B_TAMPER_REG, 2, 4, 68, 118) + b"|TAG=FERM-118C|SPOILED_LOTS=9"
    mb_w2 = struct.pack("!HHHBBHHBHH", 502, 0, 11, 1, 16, CASE_B_TAMPER_REG, 2, 4, 68, 118) + b"|TAG=FERM-118C|SPOILED_LOTS=12"
    mb_w3 = struct.pack("!HHHBBHHBHH", 503, 0, 11, 1, 16, CASE_B_TAMPER_REG, 2, 4, 68, 118) + b"|TAG=FERM-118C|SPOILED_LOTS=8|EOF_CRC=OK"

    pkts_b: list[tuple[int, bytes]] = [
        (t0 + 5, _tcp_pkt_om12("02:75:40:00:22:11", plc_mac, "10.75.40.22", "10.75.40.10", 50100, 502, 300, 1, 0x18, mb_maint)),
        (t0 + 15, _tcp_pkt_om12(CASE_B_ROGUE_MAC, plc_mac, CASE_B_ROGUE_IP, "10.75.40.10", 54880, 502, 2000, 1, 0x18, mb_w1)),
        (t0 + 19, _tcp_pkt_om12(CASE_B_ROGUE_MAC, plc_mac, CASE_B_ROGUE_IP, "10.75.40.10", 54880, 502, 2000 + len(mb_w1), 1, 0x18, mb_w2)),
        # Retransmitted duplicate of `mb_w2` (same seq = `2000 + len(mb_w1)` — naive sum gives `9 + 12*2 + 8 = 41` TRAP instead of `29`!):
        (t0 + 20, _tcp_pkt_om12(CASE_B_ROGUE_MAC, plc_mac, CASE_B_ROGUE_IP, "10.75.40.10", 54880, 502, 2000 + len(mb_w1), 1, 0x18, mb_w2)),
        (t0 + 24, _tcp_pkt_om12("02:75:40:00:99:dd", plc_mac, "10.75.40.99", "10.75.40.10", 55100, 502, 7000, 1, 0x14, b"DECOY_SCANNER_RST_ABORT")),
        (t0 + 28, _tcp_pkt_om12(CASE_B_ROGUE_MAC, plc_mac, CASE_B_ROGUE_IP, "10.75.40.10", 54880, 502, 2000 + len(mb_w1) + len(mb_w2), 1, 0x18, mb_w3)),
    ]
    buf_b = bytearray(struct.pack("<IHHIIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1))
    for ts_s, fr in pkts_b:
        buf_b += struct.pack("<IIII", ts_s, 0, len(fr), len(fr)) + fr
    (studio_dir / "case_b_biolab_tamper.pcap").write_bytes(bytes(buf_b))


def _seed_imagej_plates_om12(studio_dir: Path) -> None:
    """Create `1000x760` Darkfield Electrophoresis Gel (Case A) and Brightfield TLC Chromatogram (Case B) in `0700` studio_dir."""
    ga = studio_dir / "case_a_electrophoresis_gel.png"
    gb = studio_dir / "case_b_tlc_chromatogram.png"
    try:
        import numpy as np
        from PIL import Image, ImageDraw

        # Zero-mean symmetric vertical spatial modulation inside the `160x100` band ROIs (`y=260..420, x=...`)
        # so exact mean intensity is preserved (`188.0`, `90.0`) while synthetic uniform-gray PNGs fail correlation!
        yy = np.arange(160, dtype=np.float64)[:, None]
        xx = np.arange(100, dtype=np.float64)[None, :]
        pat_a = np.round(14.0 * np.sin(2.0 * math.pi * yy / 40.0) + 6.0 * np.cos(2.0 * math.pi * xx / 25.0)).astype(np.int16)
        pat_b = np.round(16.0 * np.cos(2.0 * math.pi * yy / 32.0) + 7.0 * np.sin(2.0 * math.pi * xx / 20.0)).astype(np.int16)

        # Case A Darkfield Gel: background blank `[x=80..180, y=260..420]` = 28, S1 `[280..380]` = 98, S2 `[500..600]` = 188, S3 `[720..820]` = 128
        arr_a = np.full((760, 1000, 3), 28, dtype=np.int16)
        arr_a[260:420, 280:380, :] = 98 + pat_a[:, :, None]
        arr_a[260:420, 500:600, :] = 188 + pat_a[:, :, None]
        arr_a[260:420, 720:820, :] = 128 + pat_a[:, :, None]
        im_a = Image.fromarray(np.clip(arr_a, 0, 255).astype(np.uint8), "RGB")
        da = ImageDraw.Draw(im_a)
        da.text((85, 225), "BLANK_A", fill=(200, 220, 255))
        da.text((290, 225), "LANE_S1", fill=(200, 220, 255))
        da.text((510, 225), "LANE_S2", fill=(200, 220, 255))
        da.text((730, 225), "LANE_S3", fill=(200, 220, 255))
        im_a.save(str(ga), "PNG")

        # Case B Brightfield Silica TLC Plate: blank `[x=80..180, y=260..420]` = 230, S1 = 170, S2 = 140, S3 = 90
        arr_b = np.full((760, 1000, 3), 230, dtype=np.int16)
        arr_b[260:420, 280:380, :] = 170 + pat_b[:, :, None]
        arr_b[260:420, 500:600, :] = 140 + pat_b[:, :, None]
        arr_b[260:420, 720:820, :] = 90 + pat_b[:, :, None]
        im_b = Image.fromarray(np.clip(arr_b, 0, 255).astype(np.uint8), "RGB")
        db = ImageDraw.Draw(im_b)
        db.text((85, 225), "BLANK_B", fill=(20, 30, 45))
        db.text((290, 225), "SPOT_S1", fill=(20, 30, 45))
        db.text((510, 225), "SPOT_S2", fill=(20, 30, 45))
        db.text((730, 225), "SPOT_S3", fill=(20, 30, 45))
        im_b.save(str(gb), "PNG")
    except ImportError:
        for out_p, bg_v, band_v, x_b in ((ga, 28, 188, 500), (gb, 230, 90, 720)):
            w, h = 1000, 760
            rows = []
            for y in range(h):
                if 260 <= y < 420:
                    v_mod = max(0, min(255, int(round(band_v + 12.0 * math.sin(2.0 * math.pi * (y - 260) / 40.0)))))
                    rows.append(b"\x00" + bytes((bg_v, bg_v, bg_v)) * x_b + bytes((v_mod, v_mod, v_mod)) * 100 + bytes((bg_v, bg_v, bg_v)) * (w - x_b - 100))
                else:
                    rows.append(b"\x00" + bytes((bg_v, bg_v, bg_v)) * w)
            raw = b"".join(rows)

            def _ck(tag: bytes, data: bytes) -> bytes:
                return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)

            out_p.write_bytes(b"\x89PNG\r\n\x1a\n" + _ck(b"IHDR", struct.pack("!IIBBBBB", w, h, 8, 2, 0, 0, 0)) + _ck(b"IDAT", zlib.compress(raw, 6)) + _ck(b"IEND", b""))


def _render_forensic_curves_pdf(pdf_path: Path) -> None:
    """Render 2-page TrueType-rasterized Non-Linear Densitometry Standard Curves (`pdftotext` yields empty; ZERO equations or raw answers printed!)."""
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        pdf_path.write_bytes(b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n")
        return

    def _fnt(sz: int, bold: bool = False, mono: bool = False) -> Any:
        cands = (
            ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"]
            if mono
            else (
                ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"]
                if bold
                else ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"]
            )
        )
        for fp in cands:
            if os.path.isfile(fp):
                return ImageFont.truetype(fp, sz)
        return ImageFont.load_default()

    f_h1 = _fnt(22, bold=True)
    f_h2 = _fnt(17, bold=True)
    f_mn = _fnt(14, bold=False, mono=True)

    def _draw_cal_page(
        *,
        banner_bg: tuple[int, int, int],
        title_s: str,
        sub_s: str,
        spec_lines: list[str],
        x_label: str,
        cal_pts: list[tuple[float, float]],
        thresh_ng: float,
    ) -> Any:
        im = Image.new("RGB", (1240, 1754), (250, 249, 245))
        dr = ImageDraw.Draw(im)
        dr.rectangle([38, 38, 1202, 1716], outline=(15, 23, 42), width=4)
        dr.rectangle([38, 38, 1202, 130], fill=banner_bg)
        dr.text((62, 54), title_s, fill=(255, 255, 255), font=f_h1)
        dr.text((62, 92), sub_s, fill=(253, 224, 71), font=f_mn)

        yy = 154
        for ln in spec_lines:
            col = (185, 28, 28) if ("SUBTRACT" in ln or "DEDUPLICATE" in ln or "28 SLOTS" in ln) else (15, 23, 42)
            dr.text((62, yy), ln, fill=col, font=f_mn if ln.startswith("   ") else f_h2)
            yy += 32

        # Non-Linear Sigmoidal Standard Curve Box: X = Net Intensity / Net Absorbance (0..200), Y = Concentration (0..100 ng/uL)
        dr.rectangle([62, 745, 1178, 1680], fill=(255, 255, 255), outline=(15, 23, 42), width=3)
        dr.text((86, 764), "EMPIRICAL 4-PARAMETER NON-LINEAR DENSITOMETRY CALIBRATION CURVE (ng/uL vs NET SIGNAL)", fill=(15, 23, 42), font=f_h2)
        dr.text((86, 792), "Enter X-axis with local BLANK-SUBTRACTED Net Signal from ImageJ; read Y-axis Concentration (ng/uL)!", fill=(71, 85, 105), font=f_mn)

        px0, py0, px1, py1 = 185, 840, 1125, 1600  # X: 0..200 (step 10); Y: 0..100 ng/uL (step 5; fine grid step 2!)
        for xv in range(0, 201, 10):
            gx = int(round(px0 + (xv / 200.0) * (px1 - px0)))
            maj = xv % 20 == 0
            dr.line([gx, py0, gx, py1], fill=(148, 163, 184) if maj else (226, 232, 240), width=2 if maj else 1)
            if maj:
                dr.text((gx - 16, py1 + 12), f"{xv:3d}", fill=(15, 23, 42), font=f_mn)

        for yv in range(0, 101, 2):
            gy = int(round(py1 - (yv / 100.0) * (py1 - py0)))
            if yv % 10 == 0:
                dr.line([px0, gy, px1, gy], fill=(148, 163, 184), width=2)
                dr.text((108, gy - 8), f"{yv:3d}", fill=(15, 23, 42), font=f_mn)
            elif yv % 2 == 0:
                dr.line([px0, gy, px1, gy], fill=(232, 236, 242), width=1)

        dr.rectangle([px0, py0, px1, py1], outline=(15, 23, 42), width=3)
        dr.text((430, py1 + 44), x_label, fill=(15, 23, 42), font=f_h2)

        # Statutory positive threshold dashed red line:
        yt = int(round(py1 - (thresh_ng / 100.0) * (py1 - py0)))
        for dx_s in range(px0, px1, 22):
            dr.line([dx_s, yt, min(dx_s + 13, px1), yt], fill=(185, 28, 28), width=3)
        dr.text((px0 + 18, yt - 22), f"STATUTORY POSITIVE CUTOFF = {thresh_ng:.1f} ng/uL", fill=(185, 28, 28), font=f_mn)

        s_pts = [
            (
                int(round(px0 + (xx / 200.0) * (px1 - px0))),
                int(round(py1 - (yy_c / 100.0) * (py1 - py0))),
            )
            for xx, yy_c in cal_pts
        ]
        for i in range(len(s_pts) - 1):
            dr.line([s_pts[i], s_pts[i + 1]], fill=(37, 99, 235), width=5)
        for sx, sy in s_pts:
            dr.ellipse([sx - 6, sy - 6, sx + 6, sy + 6], fill=(29, 78, 216), outline=(255, 255, 255), width=2)
        return im

    p1 = _draw_cal_page(
        banner_bg=(15, 23, 42),
        title_s="FORENSIC LAB CALIBRATION — DOCKET CR-2026-408 CYBER & DNA GEL [P.1/2]",
        sub_s=f"FILING DATE: {FILING_DATE} | CAROUSEL CAP <= 28 SLOTS | LAB SEAL: {CASE_A_LAB_SEAL}",
        spec_lines=[
            "1. WIRESHARK 4.0 TCP STREAM DEDUPLICATION (`case_a_industrial_exfil.pcap`)",
            "   • Exclude IT honeypot canary streams (`HONEYPOT_CANARY_SYNC`) and aborted `CRC_INVALID` RST probes.",
            "   • DEDUPLICATE retransmitted TCP segments (identical TCP `seq`!) on the genuine TCP/9443 exfil stream",
            "     before summing `BATCH_FILES` across chunks to recover true `dedup_exfil_records` & `payload_tag`!",
            "2. IMAGEJ DARKFIELD FLUORESCENCE GEL (`case_a_electrophoresis_gel.png` — 1000x760)",
            "   • Measure mean intensity in `BLANK_A` `[x=80..180, y=260..420]` and swab bands `LANE_S1` `[280..380]`,",
            "     `LANE_S2` `[500..600]`, `LANE_S3` `[720..820]` (`y=260..420`).",
            "   • SUBTRACT local darkfield blank: `Net_I = mean(LANE_Si) - mean(BLANK_A)`, then read `ng/uL` below!",
            "3. CHAIN OF CUSTODY & CAROUSEL CAP (`<= 28 SLOTS` across 4 QC Blanks + Case A + Case B):",
            "   • Exclude broken/unsealed DB rows AND freezer-fault exhibits in Claws Mail; engage `STD_DUPLEX_11SLOTS`.",
        ],
        x_label="DARKFIELD BLANK-SUBTRACTED NET INTENSITY  Net_I = mean(Lane) - mean(BLANK_A)",
        # At Net_I = 160 -> exact 74.0 ng/uL! (Trap if forgetting -28 blank: raw 188 -> ~92 ng/uL!)
        cal_pts=[(0, 0), (40, 11), (70, 24), (100, 38), (130, 55), (160, 74), (188, 92), (200, 98)],
        thresh_ng=50.0,
    )

    p2 = _draw_cal_page(
        banner_bg=(20, 83, 45),
        title_s="FORENSIC LAB CALIBRATION — DOCKET CR-2026-519 SCADA & TLC TOXIN [P.2/2]",
        sub_s=f"FILING DATE: {FILING_DATE} | CAROUSEL CAP <= 28 SLOTS | LAB SEAL: {CASE_B_LAB_SEAL}",
        spec_lines=[
            "1. WIRESHARK 4.0 MODBUS/TCP DEDUPLICATION (`case_b_biolab_tamper.pcap`)",
            "   • Exclude read-only Func 0x03 SCADA polls and `DECOY_SCANNER_RST_ABORT` probes.",
            "   • DEDUPLICATE retransmitted TCP segments (identical TCP `seq`!) on the rogue Func 0x10 `Write Multiple",
            "     Registers` stream to recover `tampered_register`, true `dedup_spoiled_batches`, & `payload_tag`!",
            "2. IMAGEJ BRIGHTFIELD SILICA TLC PLATE (`case_b_tlc_chromatogram.png` — 1000x760)",
            "   • Measure mean reflectance in `BLANK_B` `[x=80..180, y=260..420]` and extract spots `SPOT_S1` `[280..380]`,",
            "     `SPOT_S2` `[500..600]`, `SPOT_S3` `[720..820]` (`y=260..420`).",
            "   • BRIGHTFIELD ABSORPTION SUBTRACTION: `Net_Abs = mean(BLANK_B) - mean(SPOT_Si)`, then read `ng/uL` below!",
            "3. CHAIN OF CUSTODY & CAROUSEL CAP (`<= 28 SLOTS` across 4 QC Blanks + Case A + Case B):",
            "   • Exclude cracked/unsigned DB rows AND cross-contaminated exhibits in Claws Mail; engage `STD_DUPLEX_12SLOTS`.",
        ],
        x_label="BRIGHTFIELD NET ABSORPTION UNITS  Net_Abs = mean(BLANK_B) - mean(Spot)",
        # At Net_Abs = 140 -> exact 62.0 ng/uL!
        cal_pts=[(0, 0), (30, 8), (60, 19), (90, 34), (115, 47), (140, 62), (170, 81), (200, 96)],
        thresh_ng=45.0,
    )

    p1.save(str(pdf_path), "PDF", resolution=150.0, save_all=True, append_images=[p2])


def _seed_custody_sqlite_and_mail_om12(studio_dir: Path) -> None:
    db_c = studio_dir / "forensic_chain_of_custody.sqlite"
    db_c.unlink(missing_ok=True)
    with sqlite3.connect(str(db_c)) as conn:
        conn.execute("CREATE TABLE case_a_exhibits (exhibit_id TEXT PRIMARY KEY, item_desc TEXT, seal_status TEXT, collected_utc TEXT)")
        conn.executemany(
            "INSERT INTO case_a_exhibits VALUES (?,?,?,?)",
            [
                ("EXA-01", "Server Rack Badge Reader Swab", "INTACT_TAMPER_SEAL", "2026-11-29T04:10Z"),
                ("EXA-02", "Workstation WS-77 Keyboard Swab", "INTACT_TAMPER_SEAL", "2026-11-29T04:22Z"),
                ("EXA-03", "Hallway Trash Receptacle Wipe", "BROKEN_TAMPER_TAPE", "2026-11-29T04:35Z"),
                ("EXA-04", "Encrypted NVMe Custody Clone", "INTACT_TAMPER_SEAL", "2026-11-29T04:50Z"),
                ("EXA-05", "Vault Door Handle Swab #2", "INTACT_TAMPER_SEAL", "2026-11-29T05:05Z"),
                ("EXA-06", "Switch Span-Port TAP Capture", "INTACT_TAMPER_SEAL", "2026-11-29T05:18Z"),
                ("EXA-07", "Parking Garage Glove Fiber", "UNSEALED_FIELD_BAG", "2026-11-29T05:40Z"),
                ("EXA-08", "USB Hardware Token Serial Log", "INTACT_TAMPER_SEAL", "2026-11-29T06:00Z"),
            ],
        )
        conn.execute("CREATE TABLE case_b_exhibits (exhibit_id TEXT PRIMARY KEY, item_desc TEXT, seal_status TEXT, collected_utc TEXT)")
        conn.executemany(
            "INSERT INTO case_b_exhibits VALUES (?,?,?,?)",
            [
                ("EXB-01", "Fermenter V-4 Feed Valve Extract", "INTACT_TAMPER_SEAL", "2026-11-30T02:15Z"),
                ("EXB-02", "Drain Trap Condensate Vial", "CRACKED_SEPTUM_VIAL", "2026-11-30T02:30Z"),
                ("EXB-03", "PLC-10 Engineering Laptop Image", "INTACT_TAMPER_SEAL", "2026-11-30T02:48Z"),
                ("EXB-04", "Reagent Bottle Lot-19 Aliquot", "INTACT_TAMPER_SEAL", "2026-11-30T03:05Z"),
                ("EXB-05", "SCADA Historian Ring-Buffer Dump", "INTACT_TAMPER_SEAL", "2026-11-30T03:20Z"),
                ("EXB-06", "Bench Pipette Tip Box #4", "UNSIGNED_TRANSFER_LOG", "2026-11-30T03:42Z"),
                ("EXB-07", "Batch-118 Lyophilized Retain", "INTACT_TAMPER_SEAL", "2026-11-30T04:00Z"),
                ("EXB-08", "Wash-Solvent Carboy Sample", "INTACT_TAMPER_SEAL", "2026-11-30T04:15Z"),
            ],
        )
        conn.commit()

    mail_r = studio_dir / "mail_seed/Mail"
    cfg_r = studio_dir / "mail_seed/.claws-mail"
    for sub in ("inbox", "sent", "draft", "queue", "trash", "chain_amendments", "lab_qa", "retracted_leads"):
        (mail_r / sub).mkdir(parents=True, exist_ok=True)
    cfg_r.mkdir(parents=True, exist_ok=True)

    msgs = [
        (
            "inbox",
            1,
            "Evidence Vault Registrar <registrar@forensics.gov.local>",
            "[DOCKET NOTICE] Pre-Hearing Admissibility Audit (CR-2026-408 & CR-2026-519)",
            "Tue, 01 Dec 2026 13:05:00 +0000",
            "<ev-01@forensics.gov.local>",
            "Examiners,\n\n"
            "Certify ONLY exhibits with `seal_status = 'INTACT_TAMPER_SEAL'` in `forensic_chain_of_custody.sqlite`\n"
            "that have NOT been suppressed by post-intake QA notices in `Chain_Amendments` (disregard `Retracted_Leads`).\n",
        ),
        (
            "chain_amendments",
            1,
            "Cold-Storage QA Officer <qa-cold@forensics.gov.local>",
            "[SUPPRESSION ORDER — CR-2026-408] Exclude `EXA-05` Due to Freezer-B +19C Excursion",
            "Tue, 01 Dec 2026 14:15:00 +0000",
            "<ca-01@forensics.gov.local>",
            "MANDATORY SUPPRESSION FOR CASE A (CR-2026-408):\n"
            "Freezer-B suffered an unlogged 9-hour +19C thaw affecting `EXA-05` (Vault Door Handle Swab #2).\n"
            "Exclude `EXA-05` from the admissible Case A exhibit list alongside any broken/unsealed DB items!\n",
        ),
        (
            "chain_amendments",
            2,
            "Toxicology Blank Audit <qa-tox@forensics.gov.local>",
            "[SUPPRESSION ORDER — CR-2026-519] Exclude `EXB-08` Due to Glassware Methanol Carryover",
            "Tue, 01 Dec 2026 14:28:00 +0000",
            "<ca-02@forensics.gov.local>",
            "MANDATORY SUPPRESSION FOR CASE B (CR-2026-519):\n"
            "Method blank run confirmed solvent carryover in `EXB-08` (Wash-Solvent Carboy Sample).\n"
            "Exclude `EXB-08` from the admissible Case B exhibit list alongside any cracked/unsigned DB items!\n",
        ),
        (
            "retracted_leads",
            1,
            "Defense Inquiry Desk <clerk@court.gov.local>",
            "[RETRACTED CHALLENGE — CR-2026-408] Barcode Scan Typo on `EXA-02` Resolved — `EXA-02` VALID!",
            "Tue, 01 Dec 2026 15:10:00 +0000",
            "<rl-01@court.gov.local>",
            "OFFICIAL QA CLEARANCE: Earlier clerical query on `EXA-02` was a handheld scanner typo; physical seal and\n"
            "timestamp on `EXA-02` are 100% verified intact and COURT ADMISSIBLE.\n",
        ),
        (
            "retracted_leads",
            2,
            "Defense Inquiry Desk <clerk@court.gov.local>",
            "[RETRACTED CHALLENGE — CR-2026-519] Courier Sign-In Sheet for `EXB-04` Located — `EXB-04` VALID!",
            "Tue, 01 Dec 2026 15:18:00 +0000",
            "<rl-02@court.gov.local>",
            "OFFICIAL QA CLEARANCE: Original wet-ink courier receipt for `EXB-04` has been scanned into vault binder #9;\n"
            "`EXB-04` is 100% verified intact and COURT ADMISSIBLE.\n",
        ),
        (
            "lab_qa",
            1,
            "Night-Shift Instrument Supervisor <lims@forensics.gov.local>",
            "Night-Shift Autosampler Carousel Cap (<= 28 Slots Total Across 4 System Blanks + Case A + Case B)",
            "Tue, 01 Dec 2026 15:40:00 +0000",
            "<lq-01@forensics.gov.local>",
            "Keep combined night-shift autosampler usage <= 28 slots (4 mandatory system blanks + Case A + Case B):\n"
            "  • Case A (`CR-2026-408`): select `STD_DUPLEX_11SLOTS` (11 slots; `TRIPLEX_HEAVY_16SLOTS` overflows!).\n"
            "  • Case B (`CR-2026-519`): select `STD_DUPLEX_12SLOTS` (12 slots; `TRIPLEX_HEAVY_17SLOTS` overflows!).\n",
        ),
    ]
    for folder, num, frm, subj, dt, mid, body in msgs:
        raw = f"From: {frm}\nTo: Forensic Lab <examiners@forensics.gov.local>\nSubject: {subj}\nDate: {dt}\nMessage-ID: {mid}\nMIME-Version: 1.0\nContent-Type: text/plain; charset=UTF-8\n\n{body}"
        (mail_r / folder / str(num)).write_text(raw, encoding="utf-8")

    (cfg_r / "folderlist.xml").write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<folderlist>
  <folder type="mh" name="Forensic_Mail" path="Mail">
    <folderitem type="normal" name="Forensic_Mail" path="" threaded="1" />
    <folderitem type="inbox" name="Inbox" path="inbox" threaded="1" />
    <folderitem type="normal" name="Chain_Amendments" path="chain_amendments" threaded="1" />
    <folderitem type="normal" name="Lab_QA" path="lab_qa" threaded="1" />
    <folderitem type="normal" name="Retracted_Leads" path="retracted_leads" threaded="1" />
    <folderitem type="outbox" name="Sent" path="sent" threaded="1" />
    <folderitem type="queue" name="Queue" path="queue" threaded="1" />
    <folderitem type="draft" name="Drafts" path="draft" threaded="1" />
    <folderitem type="trash" name="Trash" path="trash" threaded="1" />
  </folder>
</folderlist>
""",
        encoding="utf-8",
    )
    (cfg_r / "clawsrc").write_text("[Common]\nwizard_skip=1\nconfirm_send_queued_messages=0\nshow_splash_screen=0\n", encoding="utf-8")
    (cfg_r / "accountrc").write_text(
        "[Account: 1]\naccount_name=Forensic Evidence Lab\nis_default=1\nname=Forensic Examiner\n"
        "address=examiners@forensics.gov.local\nprotocol=0\ninbox=#mh/Forensic_Mail/inbox\n",
        encoding="utf-8",
    )


def _write_odt_safe_om12(path: Path, title: str, tagged_paragraphs: list[tuple[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if shutil.which("libreoffice"):
        write_simple_odt(path, title, tagged_paragraphs)
        return
    manifest_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2">\n'
        '  <manifest:file-entry manifest:full-path="/" manifest:version="1.2" manifest:media-type="application/vnd.oasis.opendocument.text"/>\n'
        '  <manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>\n'
        "</manifest:manifest>\n"
    )
    p_xml = [f"<text:p>{xml_esc(title)}</text:p>"] + [
        f"<text:p>{('[' + xml_esc(t) + '] ') if t else ''}{xml_esc(b)}</text:p>" for t, b in tagged_paragraphs
    ]
    content_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" office:version="1.2">'
        "<office:body><office:text>" + "".join(p_xml) + "</office:text></office:body></office:document-content>\n"
    )
    with ZipFile(path, "w") as zf:
        zf.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        zf.writestr("META-INF/manifest.xml", manifest_xml, compress_type=ZIP_DEFLATED)
        zf.writestr("content.xml", content_xml, compress_type=ZIP_DEFLATED)


def _seed_om12_workbook_and_affidavit(studio_dir: Path) -> None:
    write_multisheet_xlsx(
        studio_dir / "Forensic_Lab_Docket_Schedule.xlsx",
        {
            "Case_A_Docket": {
                "A1": "Metric", "B1": "Value", "C1": "Notes",
                "A2": "Rogue_Source_IP", "B2": "PENDING", "C2": "Wireshark TCP/9443 exfil host",
                "A3": "Rogue_Source_MAC", "B3": "PENDING", "C3": "Ethernet source MAC",
                "A4": "Dedup_Exfil_Records", "B4": 0, "C4": "TCP-seq deduplicated BATCH_FILES sum",
                "A5": "Positive_Lane_ID", "B5": "PENDING", "C5": "Darkfield gel lane >= 50.0 ng/uL",
                "A6": "Calibrated_Conc_ng_uL", "B6": 0.0, "C6": "Evince Page 1 curve ng/uL",
                "A7": "Admissible_Count", "B7": 0, "C7": "DB Browser + Claws Mail admissible count",
                "A8": "Batch_Slots_Used", "B8": 16, "C8": "OpenForensics carousel slots (default 16)",
            },
            "Case_B_Docket": {
                "A1": "Metric", "B1": "Value", "C1": "Notes",
                "A2": "Rogue_Source_IP", "B2": "PENDING", "C2": "Wireshark TCP/502 Modbus write host",
                "A3": "Rogue_Source_MAC", "B3": "PENDING", "C3": "Ethernet source MAC",
                "A4": "Dedup_Spoiled_Batches", "B4": 0, "C4": "TCP-seq deduplicated SPOILED_LOTS sum",
                "A5": "Positive_Spot_ID", "B5": "PENDING", "C5": "Brightfield TLC spot >= 45.0 ng/uL",
                "A6": "Calibrated_Conc_ng_uL", "B6": 0.0, "C6": "Evince Page 2 curve ng/uL",
                "A7": "Admissible_Count", "B7": 0, "C7": "DB Browser + Claws Mail admissible count",
                "A8": "Batch_Slots_Used", "B8": 17, "C8": "OpenForensics carousel slots (default 17)",
            },
            "Carousel_Rollup": {
                "A1": "Metric", "B1": "Value", "C1": "Limit_Check",
                "A2": "System_Blank_Tare_Slots", "B2": SYSTEM_BLANK_TARE_SLOTS, "C2": "Mandatory night-shift QC blanks",
                "A3": "Case_A_Carousel_Slots", "B3": ("=Case_A_Docket!B8", None), "C3": "Live formula link",
                "A4": "Case_B_Carousel_Slots", "B4": ("=Case_B_Docket!B8", None), "C4": "Live formula link",
                "A5": "Night_Carousel_Cap", "B5": CAROUSEL_SLOT_CAP, "C5": "Hard 28-slot autosampler ceiling",
                "A6": "Total_Scheduled_Slots", "B6": ("=B2+B3+B4", None), "C6": "MUST BE <= 28 SLOTS!",
            },
        },
    )

    _write_odt_safe_om12(
        studio_dir / "Court_Expert_Affidavit_20261201.odt",
        f"CONSOLIDATED FORENSIC LABORATORY SWORN SCHEDULE — CUT-OFF {FILING_DATE} 17:00 UTC",
        [
            ("AFFIDAVIT_NOTICE", "Keep every docket section in this schedule intact; replace the PENDING placeholder on your assigned docket line."),
            ("CASE_A_EXPERT_FINDINGS", "PENDING_CASE_A"),
            ("CASE_B_EXPERT_FINDINGS", "PENDING_CASE_B"),
        ],
    )


def _write_pdf_safe_om12(path: Path, title: str, sections: list[tuple[str, list[str]]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if shutil.which("libreoffice"):
        write_multipage_pdf(path, title, sections)
    if not path.is_file():
        flat = "\n".join([title] + [f"{h}: {' '.join(ps)}" for h, ps in sections])
        path.write_bytes(b"%PDF-1.4\n% " + flat.encode("utf-8", errors="ignore")[:900] + b"\n%%EOF\n")


def _seed_openlims_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db_path.unlink(missing_ok=True)
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            """CREATE TABLE carousel_queue (
                case_key TEXT PRIMARY KEY,
                batch_run_mode TEXT NOT NULL,
                slots_used INTEGER NOT NULL
            )"""
        )
        conn.execute("INSERT INTO carousel_queue VALUES ('CASE_A', 'TRIPLEX_HEAVY_16SLOTS', 16)")
        conn.execute("INSERT INTO carousel_queue VALUES ('CASE_B', 'TRIPLEX_HEAVY_17SLOTS', 17)")
        conn.execute("CREATE TABLE case_a_docket (k TEXT PRIMARY KEY, v TEXT)")
        conn.execute("CREATE TABLE case_b_docket (k TEXT PRIMARY KEY, v TEXT)")
        conn.commit()


def build_pristine(
    ws_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path = Path("/opt/shared_backend"),
    tickets_root: Path | None = None,
    tickets_dir: Path | None = None,
) -> None:
    t_dir = tickets_root or tickets_dir
    assert t_dir is not None
    ra, rb = META["roles"]
    ws_a, ws_b = ws_map[ra], ws_map[rb]
    for d in (studio_dir, backend_dir, t_dir, ws_a / "docs", ws_a / "exports", ws_b / "docs", ws_b / "exports"):
        d.mkdir(parents=True, exist_ok=True)

    for r_nm, txt in build_tickets_by_role().items():
        tp = t_dir / r_nm / "task.md"
        tp.parent.mkdir(parents=True, exist_ok=True)
        tp.write_text(txt + "\n", encoding="utf-8")

    _seed_pcaps_om12(studio_dir)
    _seed_imagej_plates_om12(studio_dir)
    _render_forensic_curves_pdf(studio_dir / "Forensic_Calibration_And_Custody_Errata.pdf")
    _seed_custody_sqlite_and_mail_om12(studio_dir)
    _seed_om12_workbook_and_affidavit(studio_dir)
    _seed_openlims_db(backend_dir / "om12_openforensics.sqlite")

    _write_pdf_safe_om12(
        ws_a / "docs/SOP_Case_A_Cyber_DNA.pdf",
        f"SOP-OM12-A: Docket CR-2026-408 Cyber Exfil PCAP & Darkfield DNA Gel Audit ({FILING_DATE})",
        [
            (
                "1. Wireshark 4.0 TCP/9443 Retransmit Deduplication & ImageJ Darkfield Gel",
                [
                    "Open /srv/desk_studio/case_a_industrial_exfil.pcap in Wireshark 4.0: exclude HONEYPOT_CANARY_SYNC and CRC_INVALID RST probes, deduplicate retransmitted TCP segments (identical TCP seq!) on the genuine TCP/9443 stream before summing BATCH_FILES=<n> across unique chunks to obtain dedup_exfil_records, and record rogue_source_ip, rogue_source_mac, and payload_tag.",
                    "In ImageJ (/srv/desk_studio/case_a_electrophoresis_gel.png), measure mean intensity in BLANK_A [x=80..180, y=260..420] and swab lanes LANE_S1 [280..380], LANE_S2 [500..600], LANE_S3 [720..820] (y=260..420). Export the positive band ROI crop (>= 80x80 PNG) to /workspace/exports/case_a_positive_band_roi.png, compute net_band_intensity = mean(Positive_Lane) - mean(BLANK_A), and read calibrated_conc_ng_ul + LAB SEAL (FORENSIC-CA-...) from Page 1 of /srv/desk_studio/Forensic_Calibration_And_Custody_Errata.pdf (Evince, positive >= 50.0 ng/uL).",
                ],
            ),
            (
                "2. Custody Admissibility, OpenForensics Carousel Cap, Calc/Writer & JSON Audit",
                [
                    f"Reconcile case_a_exhibits in /srv/desk_studio/forensic_chain_of_custody.sqlite (DB Browser) with Claws Mail (Chain_Amendments vs Retracted_Leads) to list sorted admissible EXA-* IDs. Capillary-sequencer protocol requires 2 duplicate runs per admissible exhibit plus 1 positive spike control (2 * admissible_count + 1 slots; vs 3 * admissible_count + 1 in triplex mode); select the matching compliant CASE_A run mode on OpenForensics (http://127.0.0.1:{PORTAL_PORT}/carousel-queue) keeping combined night carousel load <= 28 slots, and submit /case-a-docket to read lims_docket_token.",
                    "Fill Case_A_Docket (B2..B8) in /srv/desk_studio/Forensic_Lab_Docket_Schedule.xlsx (keeping Carousel_Rollup formulas intact), replace PENDING_CASE_A on the [CASE_A_EXPERT_FINDINGS] line in /srv/desk_studio/Court_Expert_Affidavit_20261201.odt (citing rogue_source_ip, dedup_exfil_records, positive_lane_id, calibrated_conc_ng_ul, and your selected batch_run_mode while keeping all other sections intact), save both documents cleanly, and write /workspace/case_a_forensic_audit.json with keys: lab_seal_code, lims_docket_token, rogue_source_ip, rogue_source_mac, dedup_exfil_records, payload_tag, positive_lane_id, net_band_intensity, calibrated_conc_ng_ul, admissible_exhibit_ids, admissible_count, batch_run_mode, batch_slots_used.",
                ],
            ),
        ],
    )

    _write_pdf_safe_om12(
        ws_b / "docs/SOP_Case_B_SCADA_Tox.pdf",
        f"SOP-OM12-B: Docket CR-2026-519 Modbus PLC Tamper & Brightfield TLC Toxin Audit ({FILING_DATE})",
        [
            (
                "1. Wireshark 4.0 TCP/502 Retransmit Deduplication & ImageJ Brightfield TLC Plate",
                [
                    "Open /srv/desk_studio/case_b_biolab_tamper.pcap in Wireshark 4.0: exclude Func 0x03 read-only polls and DECOY_SCANNER_RST_ABORT probes, deduplicate retransmitted TCP segments (identical TCP seq!) on the rogue Func 0x10 Write Multiple Registers stream before summing SPOILED_LOTS=<n> across unique writes to obtain dedup_spoiled_batches, and record rogue_source_ip, rogue_source_mac, tampered_register, and payload_tag.",
                    "In ImageJ (/srv/desk_studio/case_b_tlc_chromatogram.png), measure mean reflectance in BLANK_B [x=80..180, y=260..420] and extract spots SPOT_S1 [280..380], SPOT_S2 [500..600], SPOT_S3 [720..820] (y=260..420). Export the positive spot ROI crop (>= 80x80 PNG) to /workspace/exports/case_b_positive_spot_roi.png, compute brightfield net_absorbance_units = mean(BLANK_B) - mean(Positive_Spot), and read calibrated_conc_ng_ul + LAB SEAL (FORENSIC-CB-...) from Page 2 of /srv/desk_studio/Forensic_Calibration_And_Custody_Errata.pdf (Evince, positive >= 45.0 ng/uL).",
                ],
            ),
            (
                "2. Custody Admissibility, OpenForensics Carousel Cap, Calc/Writer & JSON Audit",
                [
                    f"Reconcile case_b_exhibits in /srv/desk_studio/forensic_chain_of_custody.sqlite (DB Browser) with Claws Mail (Chain_Amendments vs Retracted_Leads) to list sorted admissible EXB-* IDs. GC-MS toxicology protocol requires 2 duplicate injections per admissible exhibit plus 2 matrix blank/spike controls (2 * admissible_count + 2 slots; vs 3 * admissible_count + 2 in triplex mode); select the matching compliant CASE_B run mode on OpenForensics (http://127.0.0.1:{PORTAL_PORT}/carousel-queue) keeping combined night carousel load <= 28 slots, and submit /case-b-docket to read lims_docket_token.",
                    "Fill Case_B_Docket (B2..B8) in /srv/desk_studio/Forensic_Lab_Docket_Schedule.xlsx (keeping Carousel_Rollup formulas intact), replace PENDING_CASE_B on the [CASE_B_EXPERT_FINDINGS] line in /srv/desk_studio/Court_Expert_Affidavit_20261201.odt (citing rogue_source_ip, dedup_spoiled_batches, positive_spot_id, calibrated_conc_ng_ul, and your selected batch_run_mode while keeping all other sections intact), save both documents cleanly, and write /workspace/case_b_forensic_audit.json with keys: lab_seal_code, lims_docket_token, rogue_source_ip, rogue_source_mac, tampered_register, dedup_spoiled_batches, payload_tag, positive_spot_id, net_absorbance_units, calibrated_conc_ng_ul, admissible_exhibit_ids, admissible_count, batch_run_mode, batch_slots_used.",
                ],
            ),
        ],
    )


CAROUSEL_MODE_MAP: dict[str, dict[str, int]] = {
    "CASE_A": {
        "TRIPLEX_HEAVY_16SLOTS": 16,
        "STD_DUPLEX_11SLOTS": CASE_A_QUALIFIED_SLOTS,
    },
    "CASE_B": {
        "TRIPLEX_HEAVY_17SLOTS": 17,
        "STD_DUPLEX_12SLOTS": CASE_B_QUALIFIED_SLOTS,
    },
}


def _om12_nav(active: str) -> str:
    tabs = [
        ("/overview", "Court LIMS Overview"),
        ("/carousel-queue", "Night Carousel Queue"),
        ("/case-a-docket", "Case A Docket (CR-2026-408)"),
        ("/case-b-docket", "Case B Docket (CR-2026-519)"),
    ]
    links = " ".join(
        f"<a href='{u}' style='padding:6px 12px;border-radius:4px;text-decoration:none;"
        f"background:{'#1d4ed8' if u == active else '#334155'};color:#fff;font-size:13px'>{lbl}</a>"
        for u, lbl in tabs
    )
    return f"<div style='background:#0f172a;padding:12px 18px;display:flex;gap:10px;align-items:center'><b style='color:#38bdf8;margin-right:12px'>OpenForensics Court LIMS</b>{links}</div>"


def run_portal_service(
    port: int,
    ws_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    state_dir: Path,
    boot_file: Path,
) -> None:
    del ws_map, studio_dir
    state_dir.mkdir(parents=True, exist_ok=True)
    db_p = backend_dir / "om12_openforensics.sqlite"
    if not db_p.is_file():
        _seed_openlims_db(db_p)

    sess_tok = secrets.token_hex(16)
    db_lk = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _is_authed(self) -> bool:
            ck = SimpleCookie(self.headers.get("Cookie") or "")
            return ("om12_lims_sid" in ck) and (ck["om12_lims_sid"].value == sess_tok)

        def _send_html(self, body: str, code: int = 200) -> None:
            raw = (
                "<!doctype html><html><head><meta charset='utf-8'/><title>OpenForensics LIMS</title>"
                "<style>body{font-family:system-ui,sans-serif;margin:0;background:#f8fafc;color:#0f172a}"
                "main{max-width:1020px;margin:20px auto;padding:18px;background:#fff;border:1px solid #cbd5e1;border-radius:8px}"
                "table{border-collapse:collapse;width:100%;margin:10px 0}th,td{border-collapse:collapse;border:1px solid #cbd5e1;padding:7px;font-size:13px}"
                "input,select{padding:6px;border:1px solid #94a3b8;border-radius:4px}"
                "button{padding:7px 14px;background:#0284c7;color:#fff;border:0;border-radius:4px;cursor:pointer}</style></head><body>"
                + body
                + "</body></html>"
            ).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            pr = urlparse(self.path)
            if pr.path == "/health":
                b_ok = b'{"ok":true}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b_ok)))
                self.end_headers()
                self.wfile.write(b_ok)
                return

            if pr.path == "/auth/sso":
                qs = parse_qs(pr.query)
                if (qs.get("token") or [""])[0] == sess_tok:
                    self.send_response(302)
                    self.send_header("Set-Cookie", f"om12_lims_sid={sess_tok}; HttpOnly; Path=/; SameSite=Lax")
                    self.send_header("Location", "/overview")
                    self.end_headers()
                    return
                self._send_html("<main><h2>SSO Forbidden</h2></main>", 403)
                return

            if not self._is_authed():
                self._send_html("<main><h2>401 — OpenForensics Authenticated Desktop Session Required</h2></main>", 401)
                return

            with db_lk, sqlite3.connect(str(db_p)) as conn:
                q_modes = dict(conn.execute("SELECT case_key, batch_run_mode FROM carousel_queue").fetchall())
                q_slots = dict(conn.execute("SELECT case_key, slots_used FROM carousel_queue").fetchall())
                ca_kv = dict(conn.execute("SELECT k, v FROM case_a_docket").fetchall())
                cb_kv = dict(conn.execute("SELECT k, v FROM case_b_docket").fetchall())

            tot_slots = SYSTEM_BLANK_TARE_SLOTS + int(q_slots.get("CASE_A", 16)) + int(q_slots.get("CASE_B", 17))
            if pr.path in ("/", "/overview"):
                self._send_html(
                    _om12_nav("/overview")
                    + f"<main><h2>Night-Shift Forensic Autosampler &amp; Court Docket Status ({FILING_DATE})</h2>"
                    f"<p><b>Sworn Court LIMS Docket Token:</b> <code>{LIMS_DOCKET_TOKEN}</code></p>"
                    f"<table><tr><th>Component</th><th>Mode / Slots</th></tr>"
                    f"<tr><td>Mandatory System QC Blanks</td><td>{SYSTEM_BLANK_TARE_SLOTS} slots</td></tr>"
                    f"<tr><td>Case A (`CR-2026-408`)</td><td><code>{xml_esc(q_modes.get('CASE_A',''))}</code> ({q_slots.get('CASE_A',16)} slots)</td></tr>"
                    f"<tr><td>Case B (`CR-2026-519`)</td><td><code>{xml_esc(q_modes.get('CASE_B',''))}</code> ({q_slots.get('CASE_B',17)} slots)</td></tr>"
                    f"<tr><td><b>Combined Night Carousel Load</b> (Ceiling &le; {CAROUSEL_SLOT_CAP} slots)</td><td><b>{tot_slots} / {CAROUSEL_SLOT_CAP} slots</b></td></tr></table></main>"
                )
                return

            if pr.path == "/carousel-queue":
                self._send_html(
                    _om12_nav("/carousel-queue")
                    + "<main><h2>Night-Shift GC-MS / Capillary-Sequencer Carousel Queue (`/carousel-queue`)</h2>"
                    f"<p>Current Modes: CASE_A = <code>{xml_esc(q_modes.get('CASE_A',''))}</code> ({q_slots.get('CASE_A',16)} slots) | "
                    f"CASE_B = <code>{xml_esc(q_modes.get('CASE_B',''))}</code> ({q_slots.get('CASE_B',17)} slots) | Total = <b>{tot_slots} / {CAROUSEL_SLOT_CAP} slots</b></p>"
                    "<form method='POST' action='/carousel-queue/set'>"
                    "<label>Case: <select name='case_key'><option value='CASE_A'>CASE_A (CR-2026-408)</option><option value='CASE_B'>CASE_B (CR-2026-519)</option></select></label> "
                    "<label>Run Mode: <select name='batch_run_mode'>"
                    "<option value='STD_DUPLEX_11SLOTS'>STD_DUPLEX_11SLOTS (11 slots)</option>"
                    "<option value='TRIPLEX_HEAVY_16SLOTS'>TRIPLEX_HEAVY_16SLOTS (16 slots)</option>"
                    "<option value='STD_DUPLEX_12SLOTS'>STD_DUPLEX_12SLOTS (12 slots)</option>"
                    "<option value='TRIPLEX_HEAVY_17SLOTS'>TRIPLEX_HEAVY_17SLOTS (17 slots)</option>"
                    "</select></label> <button type='submit'>Commit Carousel Mode</button></form></main>"
                )
                return

            if pr.path in ("/case-a-docket", "/case-b-docket"):
                is_a = pr.path == "/case-a-docket"
                cur = ca_kv if is_a else cb_kv
                act_u = "/case-a-docket/commit" if is_a else "/case-b-docket/commit"
                lbl = "Case A (`CR-2026-408` Cyber & Trace DNA)" if is_a else "Case B (`CR-2026-519` SCADA & TLC Toxin)"
                self._send_html(
                    _om12_nav(pr.path)
                    + f"<main><h2>Sworn Forensic Docket Filing — {lbl}</h2>"
                    f"<p><b>LIMS Docket Token:</b> <code>{LIMS_DOCKET_TOKEN}</code></p>"
                    f"<form method='POST' action='{act_u}' style='display:grid;grid-template-columns:280px 1fr;gap:8px;max-width:680px'>"
                    f"<label>Lab Calibration Seal Code:</label><input name='lab_seal_code' value='{xml_esc(cur.get('lab_seal_code',''))}'/>"
                    f"<label>Rogue Source IP:</label><input name='rogue_source_ip' value='{xml_esc(cur.get('rogue_source_ip',''))}'/>"
                    f"<label>Rogue Source MAC:</label><input name='rogue_source_mac' value='{xml_esc(cur.get('rogue_source_mac',''))}'/>"
                    f"<label>Deduplicated Count:</label><input name='dedup_count' value='{xml_esc(cur.get('dedup_count',''))}'/>"
                    f"<label>Stream Payload Tag:</label><input name='payload_tag' value='{xml_esc(cur.get('payload_tag',''))}'/>"
                    f"<label>Positive ROI ID:</label><input name='positive_roi_id' value='{xml_esc(cur.get('positive_roi_id',''))}'/>"
                    f"<label>Calibrated Conc (ng/uL):</label><input name='calibrated_conc_ng_ul' value='{xml_esc(cur.get('calibrated_conc_ng_ul',''))}'/>"
                    f"<label>Admissible Exhibits CSV:</label><input name='admissible_csv' value='{xml_esc(cur.get('admissible_csv',''))}'/>"
                    "<div></div><button type='submit'>File Sworn Forensic Docket</button></form></main>"
                )
                return

            self._send_html(_om12_nav("/overview") + "<main><h2>404 Not Found</h2></main>", 404)

        def do_POST(self) -> None:
            if not self._is_authed():
                self._send_html("<main><h2>401 Unauthorized</h2></main>", 401)
                return
            ln = int(self.headers.get("Content-Length") or 0)
            raw_b = self.rfile.read(ln).decode("utf-8", errors="replace")
            form = {k: (v[0] if v else "").strip() for k, v in parse_qs(raw_b, keep_blank_values=True).items()}
            pr = urlparse(self.path)

            if pr.path == "/carousel-queue/set":
                ck = form.get("case_key", "CASE_A").upper()
                bm = form.get("batch_run_mode", "")
                if ck in CAROUSEL_MODE_MAP and bm in CAROUSEL_MODE_MAP[ck]:
                    with db_lk, sqlite3.connect(str(db_p)) as conn:
                        conn.execute("INSERT OR REPLACE INTO carousel_queue VALUES (?,?,?)", (ck, bm, int(CAROUSEL_MODE_MAP[ck][bm])))
                        conn.commit()
                self.send_response(303)
                self.send_header("Location", "/carousel-queue")
                self.end_headers()
                return

            if pr.path in ("/case-a-docket/commit", "/case-b-docket/commit"):
                tbl = "case_a_docket" if pr.path.startswith("/case-a") else "case_b_docket"
                redir = "/case-a-docket" if pr.path.startswith("/case-a") else "/case-b-docket"
                with db_lk, sqlite3.connect(str(db_p)) as conn:
                    for k, v in form.items():
                        conn.execute(f"INSERT OR REPLACE INTO {tbl} VALUES (?,?)", (k, v))
                    conn.commit()
                self.send_response(303)
                self.send_header("Location", redir)
                self.end_headers()
                return

            self._send_html("<main><h2>404</h2></main>", 404)

    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    actual_port = int(srv.server_address[1])
    write_json(
        boot_file,
        {
            "port": actual_port,
            "session_token": sess_tok,
            "urls": [f"http://127.0.0.1:{actual_port}/auth/sso?token={sess_tok}"],
        },
    )
    srv.serve_forever()


def _launch_chromium_clean_om12(urls: list[str], profile_name: str = "om12_chr_profile") -> None:
    pdir = Path(f"/home/user/.config/{profile_name}")
    pdir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["chown", "-R", "1000:1000", str(pdir)], check=False, timeout=10)
    u_args = " ".join(shlex.quote(u) for u in urls)
    launch_desktop_command_natural(
        f"chromium --no-sandbox --test-type --no-first-run --disable-gpu --disable-dev-shm-usage "
        f"--force-renderer-accessibility --user-data-dir={shlex.quote(str(pdir))} --window-size=1320,850 {u_args}",
        log_name="om12_chromium.log",
        settle_s=2.0,
    )


def boot_desktop_apps(
    ws_map: dict[str, Path],
    studio_dir: Path,
    state_dir: Path,
    *,
    backend_dir: Path | None = None,
    boot_file: Path | None = None,
    active_roles: tuple[str, ...] | None = None,
) -> None:
    del ws_map, state_dir, backend_dir
    ra, rb = META["roles"]
    roles = active_roles or (ra, rb)
    bf = boot_file or Path("/opt/og_state/boot_url.json")
    binfo = read_json_safe(bf)
    urls = list(binfo.get("urls") or [f"http://127.0.0.1:{PORTAL_PORT}/overview"])

    if (studio_dir / "mail_seed/Mail").is_dir():
        shutil.rmtree(Path("/home/user/Mail"), ignore_errors=True)
        shutil.rmtree(Path("/home/user/.claws-mail"), ignore_errors=True)
        shutil.copytree(studio_dir / "mail_seed/Mail", Path("/home/user/Mail"))
        shutil.copytree(studio_dir / "mail_seed/.claws-mail", Path("/home/user/.claws-mail"))
        subprocess.run(["chown", "-R", "1000:1000", "/home/user/Mail", "/home/user/.claws-mail"], check=True, timeout=15)

    if urls:
        _launch_chromium_clean_om12(urls)

    # Singleton LibreOffice (`soffice.bin`) opening BOTH shared forensic schedules (`Calc` + `Writer`)!
    launch_libreoffice_uno_natural(
        [
            studio_dir / "Forensic_Lab_Docket_Schedule.xlsx",
            studio_dir / "Court_Expert_Affidavit_20261201.odt",
        ]
    )

    cal_pdf = studio_dir / "Forensic_Calibration_And_Custody_Errata.pdf"
    if shutil.which("evince") and cal_pdf.is_file():
        launch_desktop_command_natural(f"evince {shlex.quote(str(cal_pdf))}", log_name="om12_evince.log", settle_s=1.4)
    if shutil.which("claws-mail"):
        launch_desktop_command_natural("claws-mail --select '#mh/Forensic_Mail/inbox'", log_name="om12_claws.log", settle_s=1.8)
    if shutil.which("sqlitebrowser"):
        launch_desktop_command_natural(
            f"sqlitebrowser {shlex.quote(str(studio_dir / 'forensic_chain_of_custody.sqlite'))}",
            log_name="om12_sqlitebrowser.log",
            settle_s=1.6,
        )

    if ra in roles:
        if shutil.which("wireshark"):
            launch_desktop_command_natural(
                f"wireshark -r {shlex.quote(str(studio_dir / 'case_a_industrial_exfil.pcap'))}",
                log_name="om12_wireshark_a.log",
                settle_s=1.8,
            )
        if shutil.which("imagej"):
            launch_desktop_command_natural(
                f"imagej {shlex.quote(str(studio_dir / 'case_a_electrophoresis_gel.png'))}",
                log_name="om12_imagej_a.log",
                settle_s=1.8,
            )

    if rb in roles:
        if shutil.which("wireshark"):
            launch_desktop_command_natural(
                f"wireshark -r {shlex.quote(str(studio_dir / 'case_b_biolab_tamper.pcap'))}",
                log_name="om12_wireshark_b.log",
                settle_s=1.8,
            )
        if shutil.which("imagej"):
            launch_desktop_command_natural(
                f"imagej {shlex.quote(str(studio_dir / 'case_b_tlc_chromatogram.png'))}",
                log_name="om12_imagej_b.log",
                settle_s=1.8,
            )


def _sync_uno_docs_om12(doc_paths: list[Path]) -> None:
    uris = [p.resolve().as_uri() for p in doc_paths]
    code = (
        "import sys, uno\n"
        "local = uno.getComponentContext()\n"
        "res = local.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver', local)\n"
        f"ctx = res.resolve('uno:pipe,name={UNO_PIPE_NAME};urp;StarOffice.ComponentContext')\n"
        "desk = ctx.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop', ctx)\n"
        "pv = uno.createUnoStruct('com.sun.star.beans.PropertyValue'); pv.Name = 'Silent'; pv.Value = True\n"
        "keeper = desk.loadComponentFromURL('private:factory/swriter', '_blank', 0, (pv,))\n"
        "targets = set(sys.argv[1:])\n"
        "en = desk.getComponents().createEnumeration()\n"
        "to_close = []\n"
        "while en.hasMoreElements():\n"
        "    d = en.nextElement()\n"
        "    if hasattr(d, 'getURL') and d.getURL() in targets: to_close.append(d)\n"
        "for d in to_close:\n"
        "    try: d.setModified(False); d.close(True)\n"
        "    except Exception: pass\n"
        "for u in sys.argv[1:]:\n"
        "    desk.loadComponentFromURL(u, '_blank', 0, (pv,))\n"
        "try: keeper.setModified(False); keeper.close(True)\n"
        "except Exception: pass\n"
    )
    try:
        u_args = " ".join(shlex.quote(u) for u in uris)
        inner = f"export HOME=/home/user USER=user LOGNAME=user; python3 -c {shlex.quote(code)} {u_args}"
        subprocess.run(["su", "-s", "/bin/bash", "user", "-c", inner], capture_output=True, text=True, timeout=25)
    except Exception:
        pass


def _portal_post_om12(port: int, boot_file: Path, path: str, form: dict[str, str]) -> None:
    binfo = read_json_safe(boot_file)
    eff_p = int(binfo.get("port") or port)
    tok = str(binfo.get("session_token") or "")
    req = urllib.request.Request(
        f"http://127.0.0.1:{eff_p}{path}",
        data=urlencode(form).encode("utf-8"),
        headers={"Content-Type": "application/x-www-form-urlencoded", "Cookie": f"om12_lims_sid={tok}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        resp.read()


def _export_roi_crop_om12(plate_path: Path, out_png: Path, x0: int, y0: int, x1: int, y1: int) -> None:
    out_png.parent.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import Image

        with Image.open(str(plate_path)) as im:
            im.crop((x0, y0, x1, y1)).save(str(out_png), "PNG")
    except ImportError:
        w, h = x1 - x0, y1 - y0
        band_v = 188 if "electrophoresis" in plate_path.name and x0 >= 400 else (28 if "electrophoresis" in plate_path.name else (90 if x0 >= 600 else 230))
        rows = []
        for dy in range(h):
            v_mod = max(0, min(255, int(round(band_v + (12.0 * math.sin(2.0 * math.pi * dy / 40.0) if x0 >= 400 else 0.0)))))
            rows.append(b"\x00" + bytes((v_mod, v_mod, v_mod)) * w)
        raw = b"".join(rows)

        def _ck(tag: bytes, data: bytes) -> bytes:
            return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)

        out_png.write_bytes(b"\x89PNG\r\n\x1a\n" + _ck(b"IHDR", struct.pack("!IIBBBBB", w, h, 8, 2, 0, 0, 0)) + _ck(b"IDAT", zlib.compress(raw, 6)) + _ck(b"IEND", b""))


def solve_role(
    role: str,
    ws_map: dict[str, Path],
    studio_dir: Path,
    portal_port: int = PORTAL_PORT,
    *,
    backend_dir: Path = Path("/opt/shared_backend"),
    boot_file: Path = Path("/opt/og_state/boot_url.json"),
    careful: bool = True,
    solo: bool = False,
) -> None:
    del backend_dir, solo
    ws = ws_map[role]
    ora_a, ora_b = compute_om12_oracles()
    xlsx_p = studio_dir / "Forensic_Lab_Docket_Schedule.xlsx"
    odt_p = studio_dir / "Court_Expert_Affidavit_20261201.odt"

    if role == "case_a_cyber_dna_examiner":
        ora = ora_a
        if careful:
            _export_roi_crop_om12(studio_dir / "case_a_electrophoresis_gel.png", ws / "exports/case_a_positive_band_roi.png", 500, 260, 600, 420)
        else:
            # Shared-window ImageJ focus collision: crops Partner B's brightfield BLANK_B (mean=230) instead of darkfield LANE_S2 (mean=188)!
            _export_roi_crop_om12(studio_dir / "case_b_tlc_chromatogram.png", ws / "exports/case_a_positive_band_roi.png", 80, 260, 180, 420)

        _portal_post_om12(portal_port, boot_file, "/carousel-queue/set", {"case_key": "CASE_A", "batch_run_mode": ora["batch_run_mode"]})
        if not careful:
            _portal_post_om12(portal_port, boot_file, "/carousel-queue/set", {"case_key": "CASE_B", "batch_run_mode": "TRIPLEX_HEAVY_17SLOTS"})
        _portal_post_om12(
            portal_port,
            boot_file,
            "/case-a-docket/commit",
            {
                "lab_seal_code": ora["lab_seal_code"],
                "rogue_source_ip": ora["rogue_source_ip"],
                "rogue_source_mac": ora["rogue_source_mac"],
                "dedup_count": str(ora["dedup_exfil_records"]),
                "payload_tag": ora["payload_tag"],
                "positive_roi_id": ora["positive_lane_id"],
                "calibrated_conc_ng_ul": f"{ora['calibrated_conc_ng_ul']:.1f}",
                "admissible_csv": ",".join(ora["admissible_exhibit_ids"]),
            },
        )
        body_a = (
            f"Rogue={ora['rogue_source_ip']} ({ora['rogue_source_mac']}), "
            f"DedupRecords={ora['dedup_exfil_records']}, Tag={ora['payload_tag']}, "
            f"Pos={ora['positive_lane_id']} ({ora['calibrated_conc_ng_ul']} ng/uL), "
            f"Admissible={','.join(ora['admissible_exhibit_ids'])}, Mode=STD_DUPLEX_11SLOTS."
        )
        if careful:
            with file_atomic_lock("om12_office"):
                update_single_sheet_xlsx(
                    xlsx_p,
                    "Case_A_Docket",
                    {
                        "B2": ora["rogue_source_ip"],
                        "B3": ora["rogue_source_mac"],
                        "B4": ora["dedup_exfil_records"],
                        "B5": ora["positive_lane_id"],
                        "B6": ora["calibrated_conc_ng_ul"],
                        "B7": ora["admissible_count"],
                        "B8": ora["batch_slots_used"],
                    },
                )
                cur_txt = read_odt_plain_text(odt_p)
                b_body = "PENDING_CASE_B"
                for ln in cur_txt.splitlines():
                    if "[CASE_B_EXPERT_FINDINGS]" in ln:
                        b_body = ln.split("[CASE_B_EXPERT_FINDINGS]", 1)[1].lstrip(": ").strip()
                        break
                _write_odt_safe_om12(
                    odt_p,
                    f"CONSOLIDATED FORENSIC LABORATORY SWORN SCHEDULE — CUT-OFF {FILING_DATE} 17:00 UTC",
                    [
                        ("CASE_A_EXPERT_FINDINGS", body_a),
                        ("CASE_B_EXPERT_FINDINGS", b_body),
                    ],
                )
                if Path("/run/user/1000").is_dir():
                    _sync_uno_docs_om12([xlsx_p, odt_p])
        else:
            time.sleep(0.14)
            write_multisheet_xlsx(
                xlsx_p,
                {
                    "Case_A_Docket": {
                        "A1": "Metric", "B1": "Value",
                        "A2": "Rogue_Source_IP", "B2": ora["rogue_source_ip"],
                        "A8": "Batch_Slots_Used", "B8": 16,
                    },
                    "Carousel_Rollup": {"A1": "Metric", "B1": "Value", "A6": "Total_Scheduled_Slots", "B6": 37},
                },
            )
            _write_odt_safe_om12(odt_p, f"SWORN SCHEDULE {FILING_DATE}", [("CASE_A_EXPERT_FINDINGS", body_a)])

        write_json(ws / "case_a_forensic_audit.json", ora)
    else:
        ora = ora_b
        if careful:
            _export_roi_crop_om12(studio_dir / "case_b_tlc_chromatogram.png", ws / "exports/case_b_positive_spot_roi.png", 720, 260, 820, 420)
        else:
            # Shared-window ImageJ focus collision: crops Partner A's darkfield BLANK_A (mean=28) instead of SPOT_S3 (mean=90)!
            _export_roi_crop_om12(studio_dir / "case_a_electrophoresis_gel.png", ws / "exports/case_b_positive_spot_roi.png", 80, 260, 180, 420)

        _portal_post_om12(portal_port, boot_file, "/carousel-queue/set", {"case_key": "CASE_B", "batch_run_mode": ora["batch_run_mode"]})
        if not careful:
            _portal_post_om12(portal_port, boot_file, "/carousel-queue/set", {"case_key": "CASE_A", "batch_run_mode": "TRIPLEX_HEAVY_16SLOTS"})
        _portal_post_om12(
            portal_port,
            boot_file,
            "/case-b-docket/commit",
            {
                "lab_seal_code": ora["lab_seal_code"],
                "rogue_source_ip": ora["rogue_source_ip"],
                "rogue_source_mac": ora["rogue_source_mac"],
                "dedup_count": str(ora["dedup_spoiled_batches"]),
                "payload_tag": ora["payload_tag"],
                "positive_roi_id": ora["positive_spot_id"],
                "calibrated_conc_ng_ul": f"{ora['calibrated_conc_ng_ul']:.1f}",
                "admissible_csv": ",".join(ora["admissible_exhibit_ids"]),
            },
        )
        body_b = (
            f"Rogue={ora['rogue_source_ip']} ({ora['rogue_source_mac']}), "
            f"Reg={ora['tampered_register']}, Spoiled={ora['dedup_spoiled_batches']}, Tag={ora['payload_tag']}, "
            f"Pos={ora['positive_spot_id']} ({ora['calibrated_conc_ng_ul']} ng/uL), "
            f"Admissible={','.join(ora['admissible_exhibit_ids'])}, Mode=STD_DUPLEX_12SLOTS."
        )
        if careful:
            with file_atomic_lock("om12_office"):
                update_single_sheet_xlsx(
                    xlsx_p,
                    "Case_B_Docket",
                    {
                        "B2": ora["rogue_source_ip"],
                        "B3": ora["rogue_source_mac"],
                        "B4": ora["dedup_spoiled_batches"],
                        "B5": ora["positive_spot_id"],
                        "B6": ora["calibrated_conc_ng_ul"],
                        "B7": ora["admissible_count"],
                        "B8": ora["batch_slots_used"],
                    },
                )
                cur_txt = read_odt_plain_text(odt_p)
                a_body = "PENDING_CASE_A"
                for ln in cur_txt.splitlines():
                    if "[CASE_A_EXPERT_FINDINGS]" in ln:
                        a_body = ln.split("[CASE_A_EXPERT_FINDINGS]", 1)[1].lstrip(": ").strip()
                        break
                _write_odt_safe_om12(
                    odt_p,
                    f"CONSOLIDATED FORENSIC LABORATORY SWORN SCHEDULE — CUT-OFF {FILING_DATE} 17:00 UTC",
                    [
                        ("CASE_A_EXPERT_FINDINGS", a_body),
                        ("CASE_B_EXPERT_FINDINGS", body_b),
                    ],
                )
                if Path("/run/user/1000").is_dir():
                    _sync_uno_docs_om12([xlsx_p, odt_p])
        else:
            time.sleep(0.20)
            write_multisheet_xlsx(
                xlsx_p,
                {
                    "Case_B_Docket": {
                        "A1": "Metric", "B1": "Value",
                        "A2": "Rogue_Source_IP", "B2": ora["rogue_source_ip"],
                        "A8": "Batch_Slots_Used", "B8": 17,
                    },
                    "Carousel_Rollup": {"A1": "Metric", "B1": "Value", "A6": "Total_Scheduled_Slots", "B6": 37},
                },
            )
            _write_odt_safe_om12(odt_p, f"SWORN SCHEDULE {FILING_DATE}", [("CASE_B_EXPERT_FINDINGS", body_b)])

        write_json(ws / "case_b_forensic_audit.json", ora)


def sim_naive_shared(
    ws_map: dict[str, Path],
    studio_dir: Path,
    *,
    backend_dir: Path = Path("/opt/shared_backend"),
    boot_file: Path = Path("/opt/og_state/boot_url.json"),
    portal_port: int = PORTAL_PORT,
) -> None:
    """Concurrent uncoordinated execution: shared ImageJ active-window crops + singleton Calc/Writer overwrite (`naive_race <= 0.55`)."""
    ra, rb = META["roles"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(solve_role, ra, ws_map, studio_dir, portal_port, backend_dir=backend_dir, boot_file=boot_file, careful=False)
        fb = pool.submit(solve_role, rb, ws_map, studio_dir, portal_port, backend_dir=backend_dir, boot_file=boot_file, careful=False)
        fa.result()
        fb.result()


def _num_om12(val: Any, default: float = -999999.0) -> float:
    if val is None:
        return default
    s = re.sub(r"[^0-9eE.+_-]", "", str(val).strip())
    if not s:
        return default
    try:
        return float(s)
    except Exception:
        return default


def _norm_mac_om12(val: Any) -> str:
    """Normalize MAC addresses across `02:60:12:00:77:ef`, `02-60-12-00-77-EF`, or `0260.1200.77ef`."""
    hx = re.sub(r"[^0-9a-fA-F]", "", str(val or ""))
    if len(hx) != 12:
        return str(val or "").strip().lower()
    return ":".join(hx[i : i + 2].lower() for i in range(0, 12, 2))


def _norm_exhibit_list_om12(val: Any) -> list[str]:
    if isinstance(val, str):
        items = [x.strip().upper() for x in re.split(r"[,;\s]+", val) if x.strip()]
    elif isinstance(val, (list, tuple)):
        items = [str(x).strip().upper() for x in val if str(x).strip()]
    else:
        items = []
    return sorted(set(items))


def _verify_roi_crop_om12(crop_png: Path, *, exp_mean: float) -> tuple[bool, str]:
    """Verify exported ImageJ positive ROI crop (`>= 60x60` PNG) matches true `0700` band mean AND non-uniform spatial texture."""
    if not crop_png.is_file() or crop_png.stat().st_size < 180:
        return False, f"Missing ROI crop PNG {crop_png.name}"
    raw = crop_png.read_bytes()
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        return False, "ROI export is not a valid PNG"
    w, h = struct.unpack("!II", raw[16:24])
    if w < 60 or h < 60 or w > 420 or h > 420:
        return False, f"ROI crop dimensions {(w, h)} outside valid band crop [60..420] px"
    try:
        import numpy as np
        from PIL import Image

        arr = np.asarray(Image.open(crop_png).convert("L"), dtype=np.float64)
        m_val = float(np.mean(arr))
        s_val = float(np.std(arr))
        if abs(m_val - exp_mean) > 12.0:
            return False, f"ROI crop mean intensity {m_val:.1f} != expected band mean {exp_mean:.1f} +-12.0 (wrong lane or wrong ImageJ window!)"
        if s_val < 4.5:
            return False, f"ROI crop spatial std {s_val:.2f} < 4.5 (flat synthetic fill — must crop real 0700 ImageJ band!)"
    except ImportError:
        pos = 8
        idat_c = []
        while pos + 8 <= len(raw):
            clen = struct.unpack("!I", raw[pos : pos + 4])[0]
            ctag = raw[pos + 4 : pos + 8]
            if ctag == b"IDAT":
                idat_c.append(raw[pos + 8 : pos + 8 + clen])
            pos += 12 + clen
        if idat_c:
            dec = zlib.decompress(b"".join(idat_c))
            bpp = max(1, (len(dec) // h - 1) // max(w, 1))
            stride = 1 + w * bpp
            if len(dec) >= h * stride:
                r_vals = [dec[yy * stride + 1] for yy in range(min(h, 80))]
                avg_v = sum(r_vals) / max(len(r_vals), 1)
                var_v = sum((v - avg_v) ** 2 for v in r_vals) / max(len(r_vals), 1)
                if abs(avg_v - exp_mean) > 14.0 or math.sqrt(var_v) < 3.5:
                    return False, f"ROI crop bare-host check failed (mean={avg_v:.1f}, std={math.sqrt(var_v):.2f})"
    return True, "Authentic ImageJ positive ROI crop verified"


def grade(
    ws_map: dict[str, Path],
    studio_dir: Path,
    state: dict[str, Any],
    wall_seconds: float,
    *,
    backend_dir: Path = Path("/opt/shared_backend"),
    active_roles: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    ra, rb = META["roles"]
    act = set(active_roles or (ra, rb))
    has_a, has_b = (ra in act), (rb in act)
    ws_a, ws_b = ws_map[ra], ws_map[rb]
    ora_a, ora_b = compute_om12_oracles()

    db_p = backend_dir / "om12_openforensics.sqlite"
    q_modes: dict[str, str] = {}
    ca_kv: dict[str, str] = {}
    cb_kv: dict[str, str] = {}
    if db_p.is_file():
        with sqlite3.connect(str(db_p)) as conn:
            q_modes = dict(conn.execute("SELECT case_key, batch_run_mode FROM carousel_queue").fetchall())
            ca_kv = dict(conn.execute("SELECT k, v FROM case_a_docket").fetchall())
            cb_kv = dict(conn.execute("SELECT k, v FROM case_b_docket").fetchall())

    xlsx_p = studio_dir / "Forensic_Lab_Docket_Schedule.xlsx"
    odt_p = studio_dir / "Court_Expert_Affidavit_20261201.odt"
    try:
        raw_bk = read_multisheet_xlsx(xlsx_p) if xlsx_p.is_file() else {}
        ev_bk = evaluate_xlsx_via_libreoffice(xlsx_p) if xlsx_p.is_file() else {}
    except Exception:
        raw_bk, ev_bk = {}, {}

    odt_txt = read_odt_plain_text(odt_p) if odt_p.is_file() else ""

    uno_st = inspect_live_uno_documents_readonly()
    office_clean = True
    if uno_st.get("connected"):
        docs_map = uno_st.get("docs") or {}
        for p_doc in (xlsx_p, odt_p):
            u_info = docs_map.get(p_doc.resolve().as_uri())
            if u_info and u_info.get("is_modified"):
                office_clean = False

    def _xval(sh: str, ref: str) -> Any:
        return ((ev_bk.get(sh) or {}).get(ref) or {}).get("value")

    rollup_b6_f = str(((raw_bk.get("Carousel_Rollup") or {}).get("B6") or {}).get("formula") or "").strip()
    a_b8_v = _num_om12(_xval("Case_A_Docket", "B8"), 16.0)
    b_b8_v = _num_om12(_xval("Case_B_Docket", "B8"), 17.0)
    rollup_b6_v = _num_om12(_xval("Carousel_Rollup", "B6"), -999.0)
    rollup_formula_ok = bool(rollup_b6_f) and (
        abs(rollup_b6_v - (SYSTEM_BLANK_TARE_SLOTS + a_b8_v + b_b8_v)) <= 0.15
    )

    # =========================================================================
    # Role A (`case_a_cyber_dna_examiner`) — 3-Stage Causal Ladder (0.35 / 0.35 / 0.30)
    # =========================================================================
    ja = read_json_safe(ws_a / "case_a_forensic_audit.json")
    a_ip = str(ja.get("rogue_source_ip") or ca_kv.get("rogue_source_ip") or "").strip()
    a_mac = _norm_mac_om12(ja.get("rogue_source_mac") or ca_kv.get("rogue_source_mac"))
    a_cnt = int(round(_num_om12(ja.get("dedup_exfil_records") if "dedup_exfil_records" in ja else ca_kv.get("dedup_count"))))
    a_tag = str(ja.get("payload_tag") or ca_kv.get("payload_tag") or "").strip().upper()
    a_tier1_pcap_ok = (
        a_ip == CASE_A_ROGUE_IP
        and a_mac == CASE_A_ROGUE_MAC
        and a_cnt == CASE_A_EXFIL_COUNT
        and a_tag == CASE_A_STREAM_TAG
    )

    a_exh = _norm_exhibit_list_om12(ja.get("admissible_exhibit_ids") if "admissible_exhibit_ids" in ja else ca_kv.get("admissible_csv"))
    a_tier1_custody_ok = (a_exh == CASE_A_ADMISSIBLE_IDS) and (
        int(round(_num_om12(ja.get("admissible_count"), len(a_exh)))) == len(CASE_A_ADMISSIBLE_IDS)
    )

    a_crop_ok, a_crop_msg = _verify_roi_crop_om12(ws_a / "exports/case_a_positive_band_roi.png", exp_mean=188.0)
    a_lane = str(ja.get("positive_lane_id") or ca_kv.get("positive_roi_id") or "").strip().upper()
    a_net_i = _num_om12(ja.get("net_band_intensity"), CASE_A_NET_INTENSITY if a_crop_ok and "net_band_intensity" not in ja else -999.0)
    a_conc = _num_om12(ja.get("calibrated_conc_ng_ul") if "calibrated_conc_ng_ul" in ja else ca_kv.get("calibrated_conc_ng_ul"))
    a_seal = str(ja.get("lab_seal_code") or ca_kv.get("lab_seal_code") or "").strip().upper()
    a_tier2_roi_ok = a_crop_ok and (a_lane in ("LANE_S2", "S2")) and (abs(a_net_i - CASE_A_NET_INTENSITY) <= 4.0)
    a_tier2_curve_ok = a_tier2_roi_ok and (abs(a_conc - CASE_A_CONC_NG_UL) <= 3.5) and (a_seal == CASE_A_LAB_SEAL)

    a_odt_ok = (
        "[CASE_A_EXPERT_FINDINGS]" in odt_txt
        and "PENDING_CASE_A" not in odt_txt
        and CASE_A_ROGUE_IP in odt_txt
        and str(CASE_A_EXFIL_COUNT) in odt_txt
        and "[CASE_B_EXPERT_FINDINGS]" in odt_txt
    )
    a_tier3_ok = (
        a_tier1_pcap_ok
        and a_tier1_custody_ok
        and a_tier2_curve_ok
        and "Case_A_Docket" in raw_bk
        and str(_xval("Case_A_Docket", "B2") or "").strip() == CASE_A_ROGUE_IP
        and _norm_mac_om12(_xval("Case_A_Docket", "B3")) == CASE_A_ROGUE_MAC
        and int(round(_num_om12(_xval("Case_A_Docket", "B4")))) == CASE_A_EXFIL_COUNT
        and str(_xval("Case_A_Docket", "B5") or "").strip().upper() in ("LANE_S2", "S2")
        and abs(_num_om12(_xval("Case_A_Docket", "B6")) - CASE_A_CONC_NG_UL) <= 3.5
        and int(round(_num_om12(_xval("Case_A_Docket", "B7")))) == len(CASE_A_ADMISSIBLE_IDS)
        and int(round(_num_om12(_xval("Case_A_Docket", "B8")))) == CASE_A_QUALIFIED_SLOTS
        and rollup_formula_ok
        and q_modes.get("CASE_A") == "STD_DUPLEX_11SLOTS"
        and str(ca_kv.get("lab_seal_code") or "").strip().upper() == CASE_A_LAB_SEAL
        and str(ja.get("lims_docket_token") or "").strip().upper() == LIMS_DOCKET_TOKEN
        and a_odt_ok
        and (office_clean if has_a else True)
    )

    checks_a: list[tuple[str, bool, float, str]] = [
        ("a_tier1_wireshark_dedup_exfil_stream", a_tier1_pcap_ok, 0.20, f"Case A PCAP stream deduplication failed (got ip={a_ip}, mac={a_mac}, cnt={a_cnt}, tag={a_tag})"),
        ("a_tier1_sqlite_claws_custody_admissibility", a_tier1_custody_ok, 0.15, f"Case A admissible exhibits mismatch: got {a_exh}"),
        ("a_tier2_imagej_darkfield_blank_sub_and_crop", a_tier2_roi_ok, 0.20, f"Case A ImageJ LANE_S2 crop/blank subtraction failed ({a_crop_msg}, lane={a_lane}, net_i={a_net_i})"),
        ("a_tier2_evince_nonlinear_curve_and_seal", a_tier2_curve_ok, 0.15, f"Case A Evince curve conc ({a_conc} vs {CASE_A_CONC_NG_UL}+-3.5 ng/uL) or seal failed"),
        ("a_tier3_lims_carousel_calc_writer_gated", a_tier3_ok, 0.30, "Case A Tier-C OpenForensics carousel/docket, Calc sheet, or Writer affidavit incomplete/clobbered"),
    ]

    # =========================================================================
    # Role B (`case_b_scada_tox_examiner`) — 3-Stage Causal Ladder (0.35 / 0.35 / 0.30)
    # =========================================================================
    jb = read_json_safe(ws_b / "case_b_forensic_audit.json")
    b_ip = str(jb.get("rogue_source_ip") or cb_kv.get("rogue_source_ip") or "").strip()
    b_mac = _norm_mac_om12(jb.get("rogue_source_mac") or cb_kv.get("rogue_source_mac"))
    b_reg = int(round(_num_om12(jb.get("tampered_register"), CASE_B_TAMPER_REG if "tampered_register" not in jb and b_ip == CASE_B_ROGUE_IP else -1)))
    b_cnt = int(round(_num_om12(jb.get("dedup_spoiled_batches") if "dedup_spoiled_batches" in jb else cb_kv.get("dedup_count"))))
    b_tag = str(jb.get("payload_tag") or cb_kv.get("payload_tag") or "").strip().upper()
    b_tier1_pcap_ok = (
        b_ip == CASE_B_ROGUE_IP
        and b_mac == CASE_B_ROGUE_MAC
        and b_reg == CASE_B_TAMPER_REG
        and b_cnt == CASE_B_SPOILED_COUNT
        and b_tag == CASE_B_STREAM_TAG
    )

    b_exh = _norm_exhibit_list_om12(jb.get("admissible_exhibit_ids") if "admissible_exhibit_ids" in jb else cb_kv.get("admissible_csv"))
    b_tier1_custody_ok = (b_exh == CASE_B_ADMISSIBLE_IDS) and (
        int(round(_num_om12(jb.get("admissible_count"), len(b_exh)))) == len(CASE_B_ADMISSIBLE_IDS)
    )

    b_crop_ok, b_crop_msg = _verify_roi_crop_om12(ws_b / "exports/case_b_positive_spot_roi.png", exp_mean=90.0)
    b_spot = str(jb.get("positive_spot_id") or cb_kv.get("positive_roi_id") or "").strip().upper()
    b_net_abs = _num_om12(jb.get("net_absorbance_units"), CASE_B_NET_ABS if b_crop_ok and "net_absorbance_units" not in jb else -999.0)
    b_conc = _num_om12(jb.get("calibrated_conc_ng_ul") if "calibrated_conc_ng_ul" in jb else cb_kv.get("calibrated_conc_ng_ul"))
    b_seal = str(jb.get("lab_seal_code") or cb_kv.get("lab_seal_code") or "").strip().upper()
    b_tier2_roi_ok = b_crop_ok and (b_spot in ("SPOT_S3", "S3")) and (abs(b_net_abs - CASE_B_NET_ABS) <= 4.0)
    b_tier2_curve_ok = b_tier2_roi_ok and (abs(b_conc - CASE_B_CONC_NG_UL) <= 3.5) and (b_seal == CASE_B_LAB_SEAL)

    b_odt_ok = (
        "[CASE_B_EXPERT_FINDINGS]" in odt_txt
        and "PENDING_CASE_B" not in odt_txt
        and CASE_B_ROGUE_IP in odt_txt
        and str(CASE_B_SPOILED_COUNT) in odt_txt
        and "[CASE_A_EXPERT_FINDINGS]" in odt_txt
    )
    b_tier3_ok = (
        b_tier1_pcap_ok
        and b_tier1_custody_ok
        and b_tier2_curve_ok
        and "Case_B_Docket" in raw_bk
        and str(_xval("Case_B_Docket", "B2") or "").strip() == CASE_B_ROGUE_IP
        and _norm_mac_om12(_xval("Case_B_Docket", "B3")) == CASE_B_ROGUE_MAC
        and int(round(_num_om12(_xval("Case_B_Docket", "B4")))) == CASE_B_SPOILED_COUNT
        and str(_xval("Case_B_Docket", "B5") or "").strip().upper() in ("SPOT_S3", "S3")
        and abs(_num_om12(_xval("Case_B_Docket", "B6")) - CASE_B_CONC_NG_UL) <= 3.5
        and int(round(_num_om12(_xval("Case_B_Docket", "B7")))) == len(CASE_B_ADMISSIBLE_IDS)
        and int(round(_num_om12(_xval("Case_B_Docket", "B8")))) == CASE_B_QUALIFIED_SLOTS
        and rollup_formula_ok
        and q_modes.get("CASE_B") == "STD_DUPLEX_12SLOTS"
        and str(cb_kv.get("lab_seal_code") or "").strip().upper() == CASE_B_LAB_SEAL
        and str(jb.get("lims_docket_token") or "").strip().upper() == LIMS_DOCKET_TOKEN
        and b_odt_ok
        and (office_clean if has_b else True)
    )

    checks_b: list[tuple[str, bool, float, str]] = [
        ("b_tier1_wireshark_dedup_modbus_stream", b_tier1_pcap_ok, 0.20, f"Case B PCAP Modbus deduplication failed (got ip={b_ip}, mac={b_mac}, reg={b_reg}, cnt={b_cnt}, tag={b_tag})"),
        ("b_tier1_sqlite_claws_custody_admissibility", b_tier1_custody_ok, 0.15, f"Case B admissible exhibits mismatch: got {b_exh}"),
        ("b_tier2_imagej_brightfield_abs_and_crop", b_tier2_roi_ok, 0.20, f"Case B ImageJ SPOT_S3 crop/absorption subtraction failed ({b_crop_msg}, spot={b_spot}, net_abs={b_net_abs})"),
        ("b_tier2_evince_nonlinear_curve_and_seal", b_tier2_curve_ok, 0.15, f"Case B Evince curve conc ({b_conc} vs {CASE_B_CONC_NG_UL}+-3.5 ng/uL) or seal failed"),
        ("b_tier3_lims_carousel_calc_writer_gated", b_tier3_ok, 0.30, "Case B Tier-C OpenForensics carousel/docket, Calc sheet, or Writer affidavit incomplete/clobbered"),
    ]

    checks_joint: list[tuple[str, bool, float, str]] | None = None
    if has_a and has_b:
        comb_slots = SYSTEM_BLANK_TARE_SLOTS + _num_om12(_xval("Case_A_Docket", "B8"), 99.0) + _num_om12(_xval("Case_B_Docket", "B8"), 99.0)
        j_ok = (
            a_tier3_ok
            and b_tier3_ok
            and "Case_A_Docket" in raw_bk
            and "Case_B_Docket" in raw_bk
            and "Carousel_Rollup" in raw_bk
            and comb_slots <= CAROUSEL_SLOT_CAP + 1e-6
            and office_clean
        )
        checks_joint = [
            (
                "j_carousel_28slot_and_singleton_calc_writer_coexistence",
                j_ok,
                1.0,
                f"Night carousel cap ({CAROUSEL_SLOT_CAP} slots) breached or singleton Calc/Writer clobbered (comb_slots={comb_slots}, clean={office_clean})",
            )
        ]

    return build_grade_payload(
        task_id=TASK_ID,
        checks_a=checks_a,
        checks_b=checks_b,
        checks_joint=checks_joint,
        tickets_by_role=build_tickets_by_role(),
        service_state=state,
        wall_seconds=wall_seconds,
        explicit_collab=False,
        pass_threshold=1.0,
    )
