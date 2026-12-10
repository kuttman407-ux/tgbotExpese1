import ast, re, unittest, tempfile, sqlite3, asyncio
from decimal import Decimal
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from unittest.mock import patch
import database as db
# Проверяем оригинальную функцию из handlers.py без подключения к Telegram.
source = Path(__file__).with_name('handlers.py').read_text()
module = ast.parse(source)
ns = {'re': re, 'Decimal': Decimal}
for node in module.body:
    if isinstance(node, ast.FunctionDef) and node.name in ('parse_amounts_from_text', 'format_amount'):
        exec(compile(ast.Module(body=[node], type_ignores=[]), 'handlers.py', 'exec'), ns)
parse = ns['parse_amounts_from_text']
class CoreTests(unittest.TestCase):
    def test_input(self):
        for text in ['-500', '0', '0.001', '1000000001', '15 USD', '15 руб', '15 $', '100 200']:
            with self.subTest(text=text): self.assertEqual(parse(text), ([], 1))
        for text, value in [('15,50',1550),('0.01',1),('1000000000',100000000000),('17 сом',1700),('45.5 KGS',4550)]:
            with self.subTest(text=text): self.assertEqual(parse(text), ([value],0))
        self.assertEqual(parse('100\n200\n-500'), ([10000,20000],1))
    def test_db(self):
        with tempfile.TemporaryDirectory() as td:
            path = str(Path(td)/'expenses.db')
            async def scenario():
                await db.init_db(path)
                tz=ZoneInfo('Asia/Bishkek')
                with patch.object(db,'get_current_time',return_value=datetime(2026,11,30,23,59,59,tzinfo=tz)):
                    self.assertTrue(await db.add_expense(path,1,10,'Еда'))
                with patch.object(db,'get_current_time',return_value=datetime(2026,12,1,0,0,0,tzinfo=tz)):
                    self.assertEqual(await asyncio.gather(db.add_expense(path,1,20,'Еда'),db.add_expense(path,2,100000,'Транспорт')),[True,True])
                    self.assertEqual((await db.get_today_expenses(path,1))[0],20)
                    self.assertEqual((await db.get_month_expenses(path,1))[0],20)
                    self.assertEqual((await db.get_today_expenses(path,2))[0],100000)
                    self.assertTrue(await db.delete_last_expense(path,1))
                    self.assertEqual((await db.get_today_expenses(path,1))[0],0)
                    self.assertEqual((await db.get_today_expenses(path,2))[0],100000)
                    await db.init_db(path)
                    self.assertEqual((await db.get_today_expenses(path,2))[0],100000)
                target=str(Path(td)/'backup.db'); db.backup_db(path,target)
                with sqlite3.connect(target) as c: self.assertEqual(c.execute('select sum(amount) from expenses').fetchone()[0],100010)
            asyncio.run(scenario())
    def test_migration(self):
        with tempfile.TemporaryDirectory() as td:
            path=str(Path(td)/'expenses.db')
            with sqlite3.connect(path) as c:
                c.execute('create table expenses (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, amount REAL NOT NULL, category TEXT NOT NULL, date TEXT NOT NULL)')
                c.execute("insert into expenses values (1, 7, 15.5, 'Еда', '2026-12-01 00:00:00')")
            db._init_db_sync(path)
            with sqlite3.connect(path) as c: self.assertEqual(c.execute('select amount,typeof(amount) from expenses').fetchone(),(1550,'integer'))
            with sqlite3.connect(str(Path(td)/'expenses.before_integer.db')) as c: self.assertEqual(c.execute('select amount from expenses').fetchone()[0],15.5)
if __name__ == '__main__': unittest.main(verbosity=2)
