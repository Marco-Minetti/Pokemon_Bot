import os
import re
import time
import json
import threading
import unicodedata
import colorsys
import tkinter as tk

import pyautogui
import pytesseract
from PIL import ImageOps, ImageEnhance, ImageChops


# ============================================================
# TESSERACT SETUP
# ============================================================

TESSERACT_PATH = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

if os.path.exists(TESSERACT_PATH):
    pytesseract.pytesseract.tesseract_cmd = TESSERACT_PATH
else:
    print("Tesseract not found at:", TESSERACT_PATH)


# ============================================================
# SETTINGS
# ============================================================

pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.0

CONFIG_FILE = "offline_bot_config.json"
MAIN_TEMPLATE_FILE = "main_menu_template.png"

KEY_DELAY = 0.05
MOVE_HOLD_TIME = 0.25
SEARCH_SCAN_TIME = 0.8
ACTION_WAIT_SECONDS = 1.0
LOOP_DELAY = 0.08

YELLOW_THRESHOLD = 3
MAIN_TEMPLATE_DIFF_THRESHOLD = 55

CATCH_HP_THRESHOLD = 0.45
BALL_CONFIRM_PRESSES = 2


# ============================================================
# GLOBAL STATE
# ============================================================

bot_running = False
bot_mode = None

bot_phase = "SEARCHING"
unknown_since = None

catch_attacks_before_ball = 1
catch_attacks_done = 0

MAIN_BOXES = None
MOVE_BOXES = None
HP_BAR_BOX = None


# ============================================================
# CONFIG
# ============================================================

def convert_boxes(raw):
    if raw is None:
        return None
    return {int(k): tuple(v) for k, v in raw.items()}


def load_config():
    global MAIN_BOXES, MOVE_BOXES, HP_BAR_BOX

    if not os.path.exists(CONFIG_FILE):
        return

    try:
        with open(CONFIG_FILE, "r") as f:
            data = json.load(f)

        MAIN_BOXES = convert_boxes(data.get("MAIN_BOXES"))
        MOVE_BOXES = convert_boxes(data.get("MOVE_BOXES"))

        hp = data.get("HP_BAR_BOX")
        HP_BAR_BOX = tuple(hp) if hp else None

        if MOVE_BOXES is None and MAIN_BOXES is not None:
            MOVE_BOXES = MAIN_BOXES.copy()

        print("Loaded config.")
        print("MAIN_BOXES:", MAIN_BOXES)
        print("MOVE_BOXES:", MOVE_BOXES)
        print("HP_BAR_BOX:", HP_BAR_BOX)

    except Exception as e:
        print("Could not load config:", e)


def save_config():
    data = {
        "MAIN_BOXES": MAIN_BOXES,
        "MOVE_BOXES": MOVE_BOXES,
        "HP_BAR_BOX": HP_BAR_BOX,
    }

    with open(CONFIG_FILE, "w") as f:
        json.dump(data, f, indent=4)

    print("Saved config.")


# ============================================================
# STATUS
# ============================================================

def set_status(message):
    print(message)
    try:
        status_label.after(0, lambda: status_label.config(text=message))
    except Exception:
        pass


# ============================================================
# SCREENSHOT / OCR
# ============================================================

def screenshot_screen():
    return pyautogui.screenshot()


def clean_text(text):
    text = text.strip()
    text = re.sub(r"\s+", " ", text)
    return text


def normalize_text(text):
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def preprocess_for_ocr(image, scale=3, contrast=2.5):
    image = image.resize((image.width * scale, image.height * scale))
    image = ImageOps.grayscale(image)
    image = ImageEnhance.Contrast(image).enhance(contrast)
    return image


def ocr_crop(image, box, psm=6):
    crop = image.crop(box)
    crop = preprocess_for_ocr(crop)
    text = pytesseract.image_to_string(crop, config=f"--psm {psm}")
    return clean_text(text)


def union_box(boxes):
    values = list(boxes.values())
    x1 = min(b[0] for b in values)
    y1 = min(b[1] for b in values)
    x2 = max(b[2] for b in values)
    y2 = max(b[3] for b in values)
    return x1, y1, x2, y2


# ============================================================
# CALIBRATION
# ============================================================

def make_grid_boxes(top_left, bottom_right):
    x1, y1 = top_left
    x2, y2 = bottom_right

    mid_x = (x1 + x2) // 2
    mid_y = (y1 + y2) // 2

    return {
        0: (x1, y1, mid_x, mid_y),      # top-left
        1: (mid_x, y1, x2, mid_y),      # top-right
        2: (x1, mid_y, mid_x, y2),      # bottom-left
        3: (mid_x, mid_y, x2, y2),      # bottom-right
    }


def save_main_template():
    if MAIN_BOXES is None:
        return

    image = screenshot_screen()
    box = union_box(MAIN_BOXES)
    crop = image.crop(box)
    crop.save(MAIN_TEMPLATE_FILE)
    print("Saved main menu template.")


def calibrate_main_grid():
    global MAIN_BOXES, MOVE_BOXES

    set_status("Put mouse on TOP-LEFT corner of the whole 2x2 battle menu. Wait 3 sec.")
    time.sleep(3)
    top_left = pyautogui.position()

    set_status("Put mouse on BOTTOM-RIGHT corner of the whole 2x2 battle menu. Wait 3 sec.")
    time.sleep(3)
    bottom_right = pyautogui.position()

    MAIN_BOXES = make_grid_boxes(top_left, bottom_right)

    if MOVE_BOXES is None:
        MOVE_BOXES = MAIN_BOXES.copy()

    save_main_template()
    save_config()
    set_status("Main battle menu calibrated.")


def calibrate_move_grid():
    global MOVE_BOXES

    set_status("Go to move screen. Put mouse on TOP-LEFT corner of whole 2x2 move menu. Wait 3 sec.")
    time.sleep(3)
    top_left = pyautogui.position()

    set_status("Put mouse on BOTTOM-RIGHT corner of whole 2x2 move menu. Wait 3 sec.")
    time.sleep(3)
    bottom_right = pyautogui.position()

    MOVE_BOXES = make_grid_boxes(top_left, bottom_right)

    save_config()
    set_status("Move menu calibrated.")


def use_main_grid_for_moves():
    global MOVE_BOXES

    if MAIN_BOXES is None:
        set_status("Calibrate main menu first.")
        return

    MOVE_BOXES = MAIN_BOXES.copy()
    save_config()
    set_status("Move menu uses same grid as main menu.")


def calibrate_hp_bar():
    global HP_BAR_BOX

    set_status("Put mouse on TOP-LEFT corner of enemy HP bar. Wait 3 sec.")
    time.sleep(3)
    top_left = pyautogui.position()

    set_status("Put mouse on BOTTOM-RIGHT corner of enemy HP bar. Wait 3 sec.")
    time.sleep(3)
    bottom_right = pyautogui.position()

    HP_BAR_BOX = (top_left[0], top_left[1], bottom_right[0], bottom_right[1])

    save_config()
    set_status(f"Enemy HP bar calibrated: {HP_BAR_BOX}")


# ============================================================
# TEMPLATE MATCHING
# ============================================================

def image_average_difference(img1, img2):
    img1 = img1.convert("L").resize((240, 120))
    img2 = img2.convert("L").resize((240, 120))

    diff = ImageChops.difference(img1, img2)
    hist = diff.histogram()

    total_pixels = diff.width * diff.height
    total = sum(value * count for value, count in enumerate(hist))

    return total / total_pixels


def main_template_score(image):
    if MAIN_BOXES is None:
        return None

    if not os.path.exists(MAIN_TEMPLATE_FILE):
        return None

    try:
        template = ImageOps.grayscale(ImageOps.exif_transpose(
            __import__("PIL").Image.open(MAIN_TEMPLATE_FILE)
        ))

        crop = image.crop(union_box(MAIN_BOXES))
        score = image_average_difference(crop, template)
        return score

    except Exception:
        return None


# ============================================================
# YELLOW SELECTOR DETECTION
# ============================================================

def is_selection_yellow(r, g, b):
    return r > 150 and g > 125 and b < 130 and abs(r - g) < 130


def count_yellow_border_pixels(image, border=8):
    img = image.convert("RGB")
    width, height = img.size

    count = 0

    for x in range(width):
        for y in range(height):
            on_border = (
                x < border or
                x >= width - border or
                y < border or
                y >= height - border
            )

            if not on_border:
                continue

            r, g, b = img.getpixel((x, y))

            if is_selection_yellow(r, g, b):
                count += 1

    return count


def detect_selected_slot(image, boxes):
    if boxes is None:
        return None, {}

    scores = {}

    for slot, box in boxes.items():
        crop = image.crop(box)
        scores[slot] = count_yellow_border_pixels(crop)

    best_slot = max(scores, key=scores.get)
    best_score = scores[best_slot]

    if best_score < YELLOW_THRESHOLD:
        return None, scores

    return best_slot, scores


# ============================================================
# MOVE EFFECT DETECTION
# ============================================================

def effect_box_from_slot_box(slot_box):
    x1, y1, x2, y2 = slot_box
    w = x2 - x1
    h = y2 - y1

    return (
        x1 + int(w * 0.08),
        y1 + int(h * 0.55),
        x1 + int(w * 0.78),
        y2 - int(h * 0.08),
    )


def classify_effect_label(image):
    img = image.convert("RGB")

    red_count = 0
    green_count = 0
    yellow_count = 0
    blue_purple_count = 0

    for x in range(img.width):
        for y in range(img.height):
            r, g, b = img.getpixel((x, y))

            h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)

            if v < 0.20 or s < 0.25:
                continue

            if h < 0.05 or h > 0.94:
                red_count += 1
            elif 0.08 <= h <= 0.18:
                yellow_count += 1
            elif 0.22 <= h <= 0.45:
                green_count += 1
            elif 0.55 <= h <= 0.84:
                blue_purple_count += 1

    if blue_purple_count > 8:
        return "status"

    if red_count > 8:
        return "bad"

    if green_count > 8 or yellow_count > 8:
        return "good"

    return "normal"


def read_move_effects(image):
    if MOVE_BOXES is None:
        return {}

    effects = {}

    for slot, box in MOVE_BOXES.items():
        effect_box = effect_box_from_slot_box(box)
        crop = image.crop(effect_box)
        effects[slot] = classify_effect_label(crop)

    return effects


def effect_multiplier(kind):
    if kind == "good":
        return 2.0
    if kind == "normal":
        return 1.0
    if kind == "bad":
        return 0.05
    if kind == "status":
        return 0.0

    return 1.0


# ============================================================
# HP DETECTION
# ============================================================

def is_hp_pixel(r, g, b):
    green = g > 120 and g > r + 20 and g > b + 20
    yellow = r > 130 and g > 110 and b < 120
    red = r > 130 and g < 130 and b < 130
    return green or yellow or red


def estimate_enemy_hp_ratio():
    if HP_BAR_BOX is None:
        return None

    image = screenshot_screen()
    crop = image.crop(HP_BAR_BOX).convert("RGB")

    width, height = crop.size
    filled_columns = 0

    for x in range(width):
        has_hp = False

        for y in range(height):
            r, g, b = crop.getpixel((x, y))

            if is_hp_pixel(r, g, b):
                has_hp = True
                break

        if has_hp:
            filled_columns += 1

    return filled_columns / max(width, 1)


# ============================================================
# SCREEN STATE DETECTION
# ============================================================

def detect_screen_state():
    """
    Returns:
    MAIN_MENU
    MOVE_MENU
    MENU_UNKNOWN
    UNKNOWN

    MENU_UNKNOWN is important:
    it means there is probably a menu, so the bot must NOT walk.
    """

    image = screenshot_screen()

    main_selected, main_scores = detect_selected_slot(image, MAIN_BOXES)
    move_selected, move_scores = detect_selected_slot(image, MOVE_BOXES)

    effects = read_move_effects(image)
    has_move_colors = any(v in ["good", "bad", "status"] for v in effects.values())

    main_text = ""
    main_norm = ""

    if MAIN_BOXES is not None:
        try:
            main_text = ocr_crop(image, union_box(MAIN_BOXES), psm=6)
            main_norm = normalize_text(main_text)
        except Exception:
            pass

    main_keywords = ["fight", "bag", "pokemon", "run", "escape"]
    main_keyword_count = sum(1 for word in main_keywords if word in main_norm)

    template_score = main_template_score(image)

    if main_keyword_count >= 2:
        return {
            "state": "MAIN_MENU",
            "selected": main_selected,
            "text": main_text,
            "main_scores": main_scores,
            "move_scores": move_scores,
            "effects": effects,
            "template_score": template_score,
        }

    if template_score is not None and template_score < MAIN_TEMPLATE_DIFF_THRESHOLD:
        return {
            "state": "MAIN_MENU",
            "selected": main_selected,
            "text": main_text,
            "main_scores": main_scores,
            "move_scores": move_scores,
            "effects": effects,
            "template_score": template_score,
        }

    move_text = ""
    move_norm = ""

    if MOVE_BOXES is not None:
        try:
            move_text = ocr_crop(image, union_box(MOVE_BOXES), psm=6)
            move_norm = normalize_text(move_text)
        except Exception:
            pass

    if has_move_colors or "pp" in move_norm or "effective" in move_norm or "status" in move_norm:
        return {
            "state": "MOVE_MENU",
            "selected": move_selected,
            "text": move_text,
            "main_scores": main_scores,
            "move_scores": move_scores,
            "effects": effects,
            "template_score": template_score,
        }

    # If there is a yellow selector in either calibrated menu area,
    # it is a menu. Do not walk.
    if main_selected is not None or move_selected is not None:
        return {
            "state": "MENU_UNKNOWN",
            "selected": main_selected if main_selected is not None else move_selected,
            "text": main_text,
            "main_scores": main_scores,
            "move_scores": move_scores,
            "effects": effects,
            "template_score": template_score,
        }

    return {
        "state": "UNKNOWN",
        "selected": None,
        "text": main_text,
        "main_scores": main_scores,
        "move_scores": move_scores,
        "effects": effects,
        "template_score": template_score,
    }


# ============================================================
# KEYBOARD CONTROL
# ============================================================

def stop_all_movement():
    for key in ["w", "a", "s", "d"]:
        pyautogui.keyUp(key)


def press_key(key, delay=KEY_DELAY):
    if not bot_running:
        return
    pyautogui.press(key)
    time.sleep(delay)


def hold_key(key, duration):
    if not bot_running:
        return
    pyautogui.keyDown(key)
    time.sleep(duration)
    pyautogui.keyUp(key)


def slot_to_row_col(slot):
    return slot // 2, slot % 2


def move_selector_from_to(current_slot, target_slot):
    if current_slot is None or current_slot == target_slot:
        return

    current_row, current_col = slot_to_row_col(current_slot)
    target_row, target_col = slot_to_row_col(target_slot)

    if target_row < current_row:
        press_key("w")
    elif target_row > current_row:
        press_key("s")

    if target_col < current_col:
        press_key("a")
    elif target_col > current_col:
        press_key("d")


def ensure_slot(boxes, target_slot, timeout=2.0):
    start = time.time()

    while bot_running and time.time() - start < timeout:
        image = screenshot_screen()
        selected, scores = detect_selected_slot(image, boxes)

        if selected is None:
            stop_all_movement()
            time.sleep(0.05)
            continue

        if selected == target_slot:
            return True

        move_selector_from_to(selected, target_slot)
        time.sleep(0.12)

    return False


# ============================================================
# MOVE CHOICE
# ============================================================

def choose_best_kill_move_slot(effects):
    usable = []

    for slot in range(4):
        kind = effects.get(slot, "normal")

        if kind == "status":
            continue

        usable.append((slot, effect_multiplier(kind), kind))

    if not usable:
        return 0

    non_bad = [item for item in usable if item[2] != "bad"]

    if non_bad:
        return max(non_bad, key=lambda x: x[1])[0]

    return max(usable, key=lambda x: x[1])[0]


def choose_safe_catch_move_slot(effects):
    usable = []

    for slot in range(4):
        kind = effects.get(slot, "normal")

        if kind == "status":
            continue

        usable.append((slot, effect_multiplier(kind), kind))

    if not usable:
        return 0

    # For catching, prefer weaker but useful move:
    # bad first, then normal, then good.
    bad = [item for item in usable if item[2] == "bad"]
    if bad:
        return bad[0][0]

    normal = [item for item in usable if item[2] == "normal"]
    if normal:
        return normal[0][0]

    return min(usable, key=lambda x: x[1])[0]


# ============================================================
# BOT ACTIONS
# ============================================================

def select_fight():
    if MAIN_BOXES is None:
        set_status("Calibrate main menu first.")
        return False

    if not ensure_slot(MAIN_BOXES, 0, timeout=2.0):
        set_status("Could not select FIGHT.")
        return False

    set_status("Pressing Z on FIGHT.")
    press_key("z")
    return True


def select_bag():
    if MAIN_BOXES is None:
        set_status("Calibrate main menu first.")
        return False

    if not ensure_slot(MAIN_BOXES, 1, timeout=2.0):
        set_status("Could not select BAG.")
        return False

    set_status("Pressing Z on BAG.")
    press_key("z")
    return True


def select_move_slot(slot):
    if MOVE_BOXES is None:
        set_status("Calibrate move menu first.")
        return False

    if not ensure_slot(MOVE_BOXES, slot, timeout=2.0):
        set_status(f"Could not select move slot {slot}.")
        return False

    set_status(f"Pressing Z on move slot {slot}.")
    press_key("z")
    return True


def handle_main_menu():
    global bot_phase
    global catch_attacks_done

    stop_all_movement()

    if bot_mode == "kill":
        if select_fight():
            bot_phase = "MOVE"
            time.sleep(0.5)
        return

    if bot_mode == "catch":
        hp_ratio = estimate_enemy_hp_ratio()

        if hp_ratio is not None:
            set_status(f"Enemy HP estimate: {hp_ratio:.2f}")

        should_throw = False

        if hp_ratio is not None and hp_ratio <= CATCH_HP_THRESHOLD:
            should_throw = True

        if catch_attacks_done >= catch_attacks_before_ball:
            should_throw = True

        if should_throw:
            if select_bag():
                bot_phase = "BAG"
                time.sleep(0.5)
        else:
            if select_fight():
                bot_phase = "MOVE"
                time.sleep(0.5)


def handle_move_menu():
    global bot_phase
    global catch_attacks_done

    stop_all_movement()

    image = screenshot_screen()
    effects = read_move_effects(image)

    print("\nMOVE EFFECTS:", effects)

    if bot_mode == "kill":
        target_slot = choose_best_kill_move_slot(effects)
    else:
        target_slot = choose_safe_catch_move_slot(effects)

    if select_move_slot(target_slot):
        if bot_mode == "catch":
            catch_attacks_done += 1

        bot_phase = "WAITING"
        time.sleep(ACTION_WAIT_SECONDS)


def handle_bag_menu():
    global bot_phase

    stop_all_movement()
    set_status("Using first ball from bag.")

    # You said:
    # Bag opens on medicine.
    # Press D twice to go to Poké Balls.
    # Then Z to choose the first ball.
    press_key("d")
    press_key("d")
    time.sleep(0.2)

    press_key("z")
    time.sleep(0.2)

    for _ in range(BALL_CONFIRM_PRESSES - 1):
        press_key("z")
        time.sleep(0.2)

    bot_phase = "WAITING"
    time.sleep(1.5)


def wait_for_menu_after_movement(duration=SEARCH_SCAN_TIME):
    start = time.time()

    while time.time() - start < duration:
        data = detect_screen_state()
        state = data["state"]

        if state in ["MAIN_MENU", "MOVE_MENU", "MENU_UNKNOWN"]:
            stop_all_movement()
            return True

        time.sleep(0.05)

    return False


def walk_in_grass():
    """
    This is the ONLY place where A/D movement happens.
    It is only called in SEARCHING phase.
    """

    for key in ["a", "d"]:
        if not bot_running:
            return

        data = detect_screen_state()
        state = data["state"]

        if state in ["MAIN_MENU", "MOVE_MENU", "MENU_UNKNOWN"]:
            stop_all_movement()
            return

        hold_key(key, MOVE_HOLD_TIME)
        stop_all_movement()

        if wait_for_menu_after_movement(SEARCH_SCAN_TIME):
            return


# ============================================================
# MAIN BOT LOOP
# ============================================================

def bot_loop():
    global bot_running
    global bot_phase
    global unknown_since
    global catch_attacks_done

    set_status(f"Bot started in {bot_mode} mode.")
    time.sleep(1.0)

    while bot_running:
        data = detect_screen_state()
        state = data["state"]
        selected = data["selected"]

        if state in ["MAIN_MENU", "MOVE_MENU", "MENU_UNKNOWN"]:
            stop_all_movement()
            unknown_since = None

        if bot_phase == "SEARCHING":
            if state == "MAIN_MENU":
                set_status(f"Battle menu detected. Selected: {selected}")
                bot_phase = "MAIN"

            elif state == "MOVE_MENU":
                set_status(f"Move menu detected. Selected: {selected}")
                bot_phase = "MOVE"

            elif state == "MENU_UNKNOWN":
                set_status("Menu detected but unclear. Not walking. Treating as MAIN.")
                bot_phase = "MAIN"

            elif state == "UNKNOWN":
                walk_in_grass()

        elif bot_phase == "MAIN":
            if state in ["MAIN_MENU", "MENU_UNKNOWN"]:
                handle_main_menu()

            elif state == "MOVE_MENU":
                bot_phase = "MOVE"

            elif state == "UNKNOWN":
                stop_all_movement()
                set_status("MAIN phase but unknown screen. Waiting, not walking.")
                time.sleep(0.2)

        elif bot_phase == "MOVE":
            if state in ["MOVE_MENU", "MENU_UNKNOWN"]:
                handle_move_menu()

            elif state == "MAIN_MENU":
                bot_phase = "MAIN"

            elif state == "UNKNOWN":
                stop_all_movement()
                set_status("MOVE phase but unknown screen. Waiting, not walking.")
                time.sleep(0.2)

        elif bot_phase == "BAG":
            handle_bag_menu()

        elif bot_phase == "WAITING":
            stop_all_movement()

            if state == "MAIN_MENU":
                bot_phase = "MAIN"

            elif state == "MOVE_MENU":
                bot_phase = "MOVE"

            elif state == "MENU_UNKNOWN":
                bot_phase = "MAIN"

            elif state == "UNKNOWN":
                if unknown_since is None:
                    unknown_since = time.time()

                elapsed = time.time() - unknown_since

                set_status("Waiting after action. Not walking.")

                # If no menu returns for a while, assume the Pokémon died/caught/escaped.
                if elapsed >= 2.5:
                    bot_phase = "SEARCHING"
                    unknown_since = None
                    catch_attacks_done = 0
                    set_status("Battle ended. Searching again.")

        time.sleep(LOOP_DELAY)

    stop_all_movement()
    set_status("Bot stopped.")


# ============================================================
# GUI FUNCTIONS
# ============================================================

def start_bot(mode):
    global bot_running
    global bot_mode
    global bot_phase
    global unknown_since
    global catch_attacks_before_ball
    global catch_attacks_done

    if MAIN_BOXES is None:
        set_status("Calibrate main battle menu first.")
        return

    if MOVE_BOXES is None:
        set_status("Calibrate move menu first or click 'Use Main Grid for Moves'.")
        return

    if bot_running:
        return

    try:
        catch_attacks_before_ball = int(attacks_entry.get())
    except ValueError:
        catch_attacks_before_ball = 1

    bot_mode = mode
    bot_running = True
    bot_phase = "SEARCHING"
    unknown_since = None
    catch_attacks_done = 0

    thread = threading.Thread(target=bot_loop, daemon=True)
    thread.start()


def stop_bot():
    global bot_running
    bot_running = False
    set_status("Stopping bot...")


def test_screen_state():
    data = detect_screen_state()

    print("\nSCREEN TEST")
    print("----------------------------")
    print("State:", data["state"])
    print("Selected:", data["selected"])
    print("Text:", data["text"])
    print("Main scores:", data["main_scores"])
    print("Move scores:", data["move_scores"])
    print("Effects:", data["effects"])
    print("Main template score:", data["template_score"])
    print("----------------------------\n")

    set_status(f"State: {data['state']}, selected: {data['selected']}")


# ============================================================
# GUI
# ============================================================

load_config()

root = tk.Tk()
root.title("Offline Pokémon Bot Stable")
root.geometry("440x520")

title = tk.Label(root, text="Offline Pokémon Bot", font=("Arial", 18, "bold"))
title.pack(pady=10)

info = tk.Label(
    root,
    text="For your offline game only.\nCalibrate while the menu is visible.",
    font=("Arial", 10)
)
info.pack(pady=5)

cal_main_button = tk.Button(
    root,
    text="Calibrate Main Battle Menu",
    font=("Arial", 11),
    width=32,
    command=calibrate_main_grid
)
cal_main_button.pack(pady=4)

cal_move_button = tk.Button(
    root,
    text="Calibrate Move Menu",
    font=("Arial", 11),
    width=32,
    command=calibrate_move_grid
)
cal_move_button.pack(pady=4)

same_grid_button = tk.Button(
    root,
    text="Use Main Grid for Moves",
    font=("Arial", 11),
    width=32,
    command=use_main_grid_for_moves
)
same_grid_button.pack(pady=4)

cal_hp_button = tk.Button(
    root,
    text="Calibrate Enemy HP Bar",
    font=("Arial", 11),
    width=32,
    command=calibrate_hp_bar
)
cal_hp_button.pack(pady=4)

kill_button = tk.Button(
    root,
    text="Kill Pokémon",
    font=("Arial", 13),
    width=32,
    command=lambda: start_bot("kill")
)
kill_button.pack(pady=5)

catch_button = tk.Button(
    root,
    text="Catch Pokémon",
    font=("Arial", 13),
    width=32,
    command=lambda: start_bot("catch")
)
catch_button.pack(pady=5)

attacks_frame = tk.Frame(root)
attacks_frame.pack(pady=5)

attacks_label = tk.Label(
    attacks_frame,
    text="Catch attacks before ball:",
    font=("Arial", 10)
)
attacks_label.pack(side=tk.LEFT)

attacks_entry = tk.Entry(attacks_frame, width=5)
attacks_entry.insert(0, "1")
attacks_entry.pack(side=tk.LEFT, padx=5)

test_button = tk.Button(
    root,
    text="Test Screen State",
    font=("Arial", 11),
    width=32,
    command=test_screen_state
)
test_button.pack(pady=5)

stop_button = tk.Button(
    root,
    text="Stop Bot",
    font=("Arial", 13),
    width=32,
    command=stop_bot
)
stop_button.pack(pady=10)

status_label = tk.Label(
    root,
    text="Status: idle",
    font=("Arial", 10),
    wraplength=380
)
status_label.pack(pady=5)

root.mainloop()