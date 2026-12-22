"""Per-school API accounting. No prompts, keys, identities or responses stored."""
import datetime

class Budget:
    def __init__(self,store):
        self.store=store
        with store.tx() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS ai_budget(
               id INTEGER PRIMARY KEY CHECK(id=1),day TEXT NOT NULL,used INTEGER NOT NULL,
               cap INTEGER NOT NULL, minute INTEGER NOT NULL, recent INTEGER NOT NULL)""")
            c.execute("INSERT OR IGNORE INTO ai_budget VALUES(1,'',0,30,0,0)")

    def interval(self):
        now=self.store.clock()
        return datetime.datetime.fromtimestamp(now,datetime.timezone.utc).date().isoformat(),int(now//60)

    def state(self):
        with self.store.lock:
            row=self.store.db.execute("SELECT * FROM ai_budget WHERE id=1").fetchone()
            return {"ai_limit":row["cap"],"ai_used":row["used"] if row["day"]==self.interval()[0] else 0}

    def change(self,cap,actor):
        with self.store.tx() as c:
            c.execute("UPDATE ai_budget SET cap=? WHERE id=1",(cap,))
            self.store._log(c,actor,"ai_budget",None,str(cap))
        return self.state()

    def reserve(self,cost):
        with self.store.tx() as c:
            day,minute=self.interval()
            row=c.execute("SELECT * FROM ai_budget WHERE id=1").fetchone()
            used=row["used"] if day==row["day"] else 0
            recent=row["recent"] if minute==row["minute"] else 0
            if row["cap"] and used+cost>row["cap"]:
                return f"Лимит LabWatch на сегодня: {used} из {row['cap']}. Требуется {cost}. Выберите меньше моделей или измените лимит в Настройках."
            if recent+cost>20:
                return "Слишком много обращений за минуту. Повторите в следующую минуту."
            c.execute("UPDATE ai_budget SET day=?,used=?,minute=?,recent=? WHERE id=1",
                      (day,used+cost,minute,recent+cost))
        return None
