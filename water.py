#!/usr/bin/env python3
import argparse
import re
import sqlite3
import sys
from datetime import datetime, date
from pathlib import Path

DB_DIR = Path(__file__).parent / ".data"
DB_PATH = DB_DIR / "records.db"
DAILY_GOAL = 2000
DEFAULT_CUP = 250

SCHEDULE = [
    ("7:00", "起床空腹", 0.15),
    ("9:30", "上午中段", 0.14),
    ("11:30", "午餐前", 0.12),
    ("13:30", "午餐后", 0.12),
    ("15:30", "下午中段", 0.15),
    ("17:30", "下班/放学前", 0.17),
    ("21:00", "睡前1小时", 0.15),
]


def init_db():
    DB_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute("""
        CREATE TABLE IF NOT EXISTS records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            drink_name TEXT NOT NULL,
            amount_ml INTEGER NOT NULL,
            created_at TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS config (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
    """)
    conn.commit()
    return conn


def today_total(conn):
    today_str = date.today().strftime("%Y-%m-%d")
    cur = conn.execute(
        "SELECT COALESCE(SUM(amount_ml), 0) FROM records WHERE created_at LIKE ?",
        (f"{today_str}%",),
    )
    return cur.fetchone()[0]


def get_config_value(conn, key, default=None):
    cur = conn.execute("SELECT value FROM config WHERE key = ?", (key,))
    row = cur.fetchone()
    return row[0] if row else default


def set_config_value(conn, key, value):
    conn.execute(
        "INSERT OR REPLACE INTO config (key, value) VALUES (?, ?)",
        (key, str(value)),
    )
    conn.commit()


def get_daily_goal(conn):
    goal_str = get_config_value(conn, "daily_goal")
    if goal_str:
        return int(goal_str)
    return DAILY_GOAL


def init_config(conn):
    if get_config_value(conn, "daily_goal"):
        return

    print()
    print("  ╔════════════════════════════════════════╗")
    print("  ║  欢迎使用喝水小助手！首次使用请设置   ║")
    print("  ╚════════════════════════════════════════╝")
    print()

    try:
        raw = input("  请输入您的体重（kg）：").strip()
        weight = float(raw)

        print()
        print("  请选择每日饮水量计算方式：")
        print("    1. 保守计算：体重 × 30ml")
        print("    2. 适中计算：体重 × 33ml")
        print("    3. 积极计算：体重 × 35ml")
        choice = input("  请选择（1/2/3，默认2）：").strip()

        multiplier = {"1": 30, "2": 33, "3": 35}.get(choice, 33)
        daily_goal = int(weight * multiplier)

        set_config_value(conn, "weight", str(int(weight)))
        set_config_value(conn, "multiplier", str(multiplier))
        set_config_value(conn, "daily_goal", str(daily_goal))
        set_config_value(conn, "goal_source", "auto")

        print()
        print(f"  ✅ 已根据您的体重（{int(weight)}kg）× {multiplier}ml 设置目标")
        print(f"  📌 每日饮水目标：{daily_goal}ml")
        print(f"  📌 您可以随时输入 config 修改设置")
    except (ValueError, EOFError, KeyboardInterrupt):
        set_config_value(conn, "daily_goal", str(DAILY_GOAL))
        set_config_value(conn, "goal_source", "default")
        print()
        print(f"  ℹ️  已使用默认每日目标：{DAILY_GOAL}ml")
    print()


def show_config(conn):
    weight = get_config_value(conn, "weight")
    multiplier = get_config_value(conn, "multiplier")
    goal = get_daily_goal(conn)
    source = get_config_value(conn, "goal_source", "default")

    print()
    print("  ⚙️  当前设置")
    print("  ────────────────────────")

    if source == "manual":
        print(f"  目标来源：手动设置")
        if weight:
            print(f"  体重：{weight}kg（参考值，不影响手动目标）")
    elif weight:
        print(f"  体重：{weight}kg")
        print(f"  计算系数：{multiplier}ml/kg")
        print(f"  目标来源：根据体重自动计算")
    else:
        print(f"  目标来源：默认值")

    print(f"  每日目标：{goal}ml")
    print()
    print("  支持的命令：")
    print("    config                 查看当前设置")
    print("    config weight <kg>     设置体重（将重新计算目标）")
    print("    config goal <ml>       手动设置每日目标")
    print("    config multiplier <n>  设置计算系数（30~35）")
    print("  ────────────────────────")
    print()


def show_schedule(conn):
    goal = get_daily_goal(conn)
    ratios = [r for _, _, r in SCHEDULE]
    amounts = [round(goal * r) for _, _, r in SCHEDULE]
    diff = goal - sum(amounts)
    if diff != 0:
        amounts[-1] += diff

    print()
    print(f"  ╔══════════════════════════════════════╗")
    print(f"  ║      💧 黄金喝水时间表               ║")
    print(f"  ║      每日目标：{goal}ml{' ' * (15 - len(str(goal)))} ║")
    print(f"  ╚══════════════════════════════════════╝")
    print()
    print(f"  {'时段':<14} {'建议量':<10} {'占比'}")
    print(f"  ───────────────────────────────────────")
    for (time_str, label, _), amount in zip(SCHEDULE, amounts):
        pct = amount / goal * 100
        print(f"  {time_str:<6} {label:<8} {amount:<5}ml  {pct:.0f}%")
    print(f"  ───────────────────────────────────────")
    print(f"  {'合计':<14} {goal:<5}ml  100%")
    print()


def handle_config(conn, args):
    parts = args.split()
    if len(parts) == 1:
        show_config(conn)
        return

    sub = parts[1]
    if sub == "weight" and len(parts) >= 3:
        try:
            weight = float(parts[2])
            multiplier = int(get_config_value(conn, "multiplier", "33"))
            daily_goal = int(weight * multiplier)
            set_config_value(conn, "weight", str(int(weight)))
            set_config_value(conn, "multiplier", str(multiplier))
            set_config_value(conn, "daily_goal", str(daily_goal))
            set_config_value(conn, "goal_source", "auto")
            print(f"  ✅ 已更新体重为 {int(weight)}kg，每日目标：{daily_goal}ml")
        except ValueError:
            print("  ❌ 体重格式错误，请使用数字，例如：config weight 70")

    elif sub == "goal" and len(parts) >= 3:
        try:
            goal = int(parts[2])
            set_config_value(conn, "daily_goal", str(goal))
            set_config_value(conn, "goal_source", "manual")
            print(f"  ✅ 已手动设置每日目标：{goal}ml")
        except ValueError:
            print("  ❌ 目标格式错误，请使用数字，例如：config goal 2500")

    elif sub == "multiplier" and len(parts) >= 3:
        try:
            multiplier = int(parts[2])
            if multiplier < 30 or multiplier > 35:
                print("  ❌ 系数范围应为 30~35")
                return
            weight = get_config_value(conn, "weight")
            if weight:
                weight = float(weight)
                daily_goal = int(weight * multiplier)
                set_config_value(conn, "multiplier", str(multiplier))
                set_config_value(conn, "daily_goal", str(daily_goal))
                set_config_value(conn, "goal_source", "auto")
                print(f"  ✅ 已更新系数为 {multiplier}，每日目标：{daily_goal}ml")
            else:
                print("  ❌ 请先设置体重：config weight <kg>")
        except ValueError:
            print("  ❌ 系数格式错误，请使用数字，例如：config multiplier 33")

    else:
        print("  ❌ 未知配置项，支持：weight / goal / multiplier")


def draw_cup(pct):
    height = 6
    fill = round(height * pct)
    top = "    ╭──────╮"
    bottom = ["    ╰──┬───╯",
              "     ╭─┴──╮",
              "     │ ╭╮ │",
              "     ╰─╯╰─╯"]
    body = []
    for i in range(height):
        if i < height - fill:
            body.append("    │      │")
        else:
            body.append("    │~~~~~~│")
    return "\n".join([top] + body + bottom)


def add_record(drink_name, amount_ml, conn=None, at_time=None):
    close = conn is None
    if conn is None:
        conn = init_db()
    if at_time:
        now_str = f"{date.today().strftime('%Y-%m-%d')} {at_time}:00"
    else:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        "INSERT INTO records (drink_name, amount_ml, created_at) VALUES (?, ?, ?)",
        (drink_name, amount_ml, now_str),
    )
    conn.commit()
    total = today_total(conn)
    goal = get_daily_goal(conn)
    if close:
        conn.close()

    pct = min(total / goal, 1.0)
    display_time = at_time if at_time else datetime.now().strftime('%H:%M')
    print()
    print(draw_cup(pct))
    print()
    print(f"  ✓ 已记录：{drink_name}  {amount_ml}ml")
    print(f"  ⏰ {display_time}")
    print(f"  ─────────────────────")
    print(f"  今日共饮：{total}ml / {goal}ml")
    bar_len = 20
    filled = round(bar_len * pct)
    bar = "█" * filled + "░" * (bar_len - filled)
    print(f"  [{bar}] {pct * 100:.0f}%")
    if total >= goal:
        print()
        print("  🎉 太棒了！今日饮水目标已达成！")


def show_date(target_date):
    conn = init_db()
    date_str = target_date.strftime("%Y-%m-%d")
    cur = conn.execute(
        "SELECT drink_name, amount_ml, created_at FROM records WHERE created_at LIKE ? ORDER BY created_at",
        (f"{date_str}%",),
    )
    rows = cur.fetchall()
    goal = get_daily_goal(conn)
    conn.close()

    total = sum(r[1] for r in rows)
    pct = min(total / goal, 1.0)

    print()
    print(f"  📅 {date_str} 饮水记录")
    print(f"  ─────────────────────────────────────")

    if not rows:
        print(f"  今天还没有喝水记录，记得多喝水哦！")
        print()
        print(draw_cup(0))
        return

    print(draw_cup(pct))
    print()
    for r in rows:
        ts = r[2]
        t = ts.split(" ")[1] if " " in ts else ts
        t = t[:5]
        print(f"  {t}  │  {r[0]}  {r[1]}ml")
    print(f"  ─────────────────────────────────────")
    print(f"  总计：{total}ml / {goal}ml")
    bar_len = 20
    filled = round(bar_len * pct)
    bar = "█" * filled + "░" * (bar_len - filled)
    print(f"  [{bar}] {pct * 100:.0f}%")


def show_stats():
    conn = init_db()
    cur = conn.execute("""
        SELECT DATE(created_at) as d, SUM(amount_ml) as total,
               COUNT(*) as cnt
        FROM records
        GROUP BY d
        ORDER BY d DESC
        LIMIT 7
    """)
    rows = cur.fetchall()
    goal = get_daily_goal(conn)
    conn.close()

    print()
    print(f"  📊 最近 7 天饮水统计")
    print(f"  ─────────────────────────────────────")

    if not rows:
        print("  暂无数据")
        return

    for r in rows:
        d = r[0]
        total = r[1]
        cnt = r[2]
        pct = min(total / goal, 1.0)
        bar_len = 15
        filled = round(bar_len * pct)
        bar = "█" * filled + "░" * (bar_len - filled)
        label = f"{d} ({cnt}次)"
        print(f"  {label:22s} {bar} {total}ml")
    print(f"  ─────────────────────────────────────")
    print(f"  每日目标：{goal}ml")


def parse_and_record(text, conn=None):
    text = text.strip()

    at_time = None
    time_match = re.match(r'^(\d{1,2}):(\d{2})\s*(.*)', text)
    if time_match:
        h, m, suffix = time_match.groups()
        h, m = int(h), int(m)
        if 0 <= h <= 23 and 0 <= m <= 59:
            at_time = f"{h:02d}:{m:02d}"
            suffix = suffix.strip()
            if suffix:
                text = suffix
            else:
                add_record("一杯水", DEFAULT_CUP, conn, at_time)
                return

    known = {"一杯水": (DEFAULT_CUP, "一杯水"),
             "半杯水": (DEFAULT_CUP // 2, "半杯水"),
             "一壶茶": (500, "一壶茶"),
             "一瓶东方树叶": (500, "东方树叶"),
             "东方树叶": (500, "东方树叶"),
             "一瓶矿泉水": (550, "矿泉水"),
             "矿泉水": (550, "矿泉水"),
             "一听可乐": (330, "可乐"),
             "可乐": (330, "可乐"),
             "一罐可乐": (330, "可乐"),
             "一杯咖啡": (300, "咖啡"),
             "咖啡": (300, "咖啡")}

    text_lower = text.lower()
    if text in known:
        add_record(known[text][1], known[text][0], conn, at_time)
        return

    m = re.search(r'(\d+)\s*ml', text, re.IGNORECASE)
    if m:
        amount = int(m.group(1))
        name = text[:m.start()].strip()
        if not name or name == str(amount):
            name = text
        add_record(name, amount, conn, at_time)
        return

    m = re.search(r'^(.+?)\s+(\d+)$', text)
    if m:
        name = m.group(1).strip()
        amount = int(m.group(2))
        add_record(name, amount, conn, at_time)
        return

    add_record(text, DEFAULT_CUP, conn, at_time)


def print_banner():
    print()
    print("  ╔══════════════════════════════╗")
    print("  ║   🥤  aqua-track · 喝水小助手 ║")
    print("  ║    记录每一口，健康每一天     ║")
    print("  ╚══════════════════════════════╝")
    print()


def print_help():
    print_banner()
    print("  📖 使用说明")
    print("  ─────────────────────────────────────")
    print("  快速记录：")
    print("    一杯水             记录一杯水（默认250ml）")
    print("    半杯水             记录半杯水（125ml）")
    print("    东方树叶 500       记录指定饮品（数字=毫升）")
    print("    咖啡 300ml         同上，支持ml后缀")
    print("    7:00 一杯水        指定时间记录（时:分 饮品 量）")
    print("    7:00 咖啡 300      指定时间记录带ml数")
    print()
    print("  查询：")
    print("    today             查看今日记录明细")
    print("    2026-06-15        查看某天记录")
    print("    stats             查看最近7天统计")
    print()
    print("  配置与建议：")
    print("    config            查看/修改个人设置")
    print("    config weight 70  设置体重（自动计算目标）")
    print("    config goal 2500  手动设置每日目标")
    print("    schedule          查看黄金喝水时间表")
    print()
    print("  交互模式：")
    print("    ./water.py         直接运行进入交互模式")
    print()
    print("  其他：")
    print("    help              显示本帮助")
    print("    exit              退出")
    print("  ─────────────────────────────────────")
    print()


def interactive():
    conn = init_db()
    init_config(conn)
    print_banner()
    show_date(date.today())
    print()
    print("  输入 help 查看帮助，exit 退出")
    print()

    while True:
        try:
            raw = input("  🥤 ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break

        if not raw:
            continue

        cmd = raw.lower()

        if cmd in ("exit", "quit", "q"):
            break
        elif cmd in ("help", "h", "--help", "-h"):
            print_help()
        elif cmd in ("today", "t", "-t", "--today"):
            show_date(date.today())
        elif cmd in ("stats", "--stats"):
            show_stats()
        elif cmd in ("schedule", "s", "--schedule"):
            show_schedule(conn)
        elif cmd.startswith("config"):
            handle_config(conn, raw.lower())
        elif cmd.startswith("show "):
            rest = cmd[5:].strip()
            try:
                d = datetime.strptime(rest, "%Y-%m-%d").date()
                show_date(d)
            except ValueError:
                print(f"  ❌ 日期格式错误，请使用 YYYY-MM-DD 格式，例如：show 2026-06-15")
        else:
            try:
                d = datetime.strptime(raw, "%Y-%m-%d").date()
                show_date(d)
            except ValueError:
                parse_and_record(raw, conn)
        print()

    conn.close()
    print("  👋 再见！记得多喝水！")


def main():
    args = sys.argv[1:]

    if not args:
        interactive()
        return

    cmd = " ".join(args).strip()

    if cmd in ("-h", "--help", "help"):
        print_help()
        return

    if cmd in ("today", "-t", "--today", "t"):
        show_date(date.today())
        return

    if cmd in ("stats", "--stats"):
        show_stats()
        return

    if cmd in ("schedule", "--schedule", "s"):
        conn = init_db()
        show_schedule(conn)
        conn.close()
        return

    if cmd.startswith("config"):
        conn = init_db()
        handle_config(conn, cmd)
        conn.close()
        return

    if cmd.startswith("show "):
        rest = cmd[5:].strip()
        try:
            d = datetime.strptime(rest, "%Y-%m-%d").date()
            show_date(d)
        except ValueError:
            print(f"日期格式错误，请使用 YYYY-MM-DD 格式")
            sys.exit(1)
        return

    try:
        d = datetime.strptime(cmd, "%Y-%m-%d").date()
        show_date(d)
        return
    except ValueError:
        pass

    conn = init_db()
    parse_and_record(cmd, conn)
    conn.close()


if __name__ == "__main__":
    main()