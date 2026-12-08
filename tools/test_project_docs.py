"""Validate project documentation against the retained source baseline."""
import hashlib
import ast
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit
import unittest

ROOT = Path(__file__).resolve().parents[1]
BASELINE_SHA256 = '380f2c5fb333bb19ca90714ce48fde858fc3fe7155a22b52c0d681a07f9be985'
DOCUMENT = ROOT / '产品说明-2026-11-28.md'
MODULES = ('账号与人物画像', '通知采集与整理', '通知分类与竞赛名单',
           '通知订阅与推送', '通知阅读与个人管理', '社区', '管理与运行维护')


class ProjectDocsTests(unittest.TestCase):
    def test_original_product_document_is_preserved_byte_for_byte(self):
        original = ROOT / 'docs/archive/产品说明-2026-11-28.原版.md'
        self.assertEqual(hashlib.sha256(original.read_bytes()).hexdigest(), BASELINE_SHA256)

    def test_current_interface_table_matches_registered_source_routes(self):
        src = ROOT / 'backend/src/campus_backend'
        app = ast.parse((src / 'app.py').read_text())
        registered = {node.args[0].id for node in ast.walk(app)
                      if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                      and node.func.attr == 'include_router'}
        files = [src / 'app.py']
        for node in app.body:
            if isinstance(node, ast.ImportFrom) and node.module and node.module.endswith(('.router', '.v2_router')):
                if any((name.asname or name.name) in registered for name in node.names):
                    files.append(src.joinpath(*node.module.split('.')).with_suffix('.py'))
        actual = set()
        for path in files:
            tree = ast.parse(path.read_text())
            prefix = ''
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'APIRouter':
                    prefix = next((ast.literal_eval(k.value) for k in node.keywords if k.arg == 'prefix'), '')
            for node in ast.walk(tree):
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                for decorator in node.decorator_list:
                    if (isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute)
                            and decorator.func.attr in {'get', 'post', 'put', 'patch', 'delete'}):
                        actual.add((decorator.func.attr.upper(), prefix + ast.literal_eval(decorator.args[0])))
        documented = re.findall(r'^\| (GET|POST|PATCH|PUT|DELETE) \| `([^`]+)`', DOCUMENT.read_text(), re.M)
        self.assertEqual(len(documented), len(set(documented)), 'duplicate route in document')
        self.assertEqual(set(documented), actual)
        self.assertEqual(len(actual), 44)

    def test_schedule_scope_is_consistent_across_documents(self):
        overview = DOCUMENT.read_text()
        brief = (ROOT / '项目板块划分简要.md').read_text()
        guide = (ROOT / '工程各模块交付要求.md').read_text()
        for text in (overview, brief):
            self.assertIn('通知、社区、我的、个性化日程表', text)
        for text in (overview, brief, guide):
            self.assertIn('个性化日程表', text)
            self.assertIn('后端已实现', text)
            self.assertIn('37 项', text)
            self.assertNotIn('个性化日程表（预留）', text)
        self.assertIn('## 8 个性化日程表', guide)
        self.assertIn('`GET /v2/me/schedule`', guide)
        self.assertIn('`GET /v2/me/schedule/{contest_id}`', guide)

    def test_current_document_local_links_resolve(self):
        for path in (DOCUMENT, ROOT / '项目板块划分简要.md'):
            for target in re.findall(r'\]\(([^)]+)\)', path.read_text()):
                parsed = urlsplit(target)
                if parsed.scheme or not parsed.path:
                    continue
                resolved = path.parent / unquote(parsed.path)
                self.assertTrue(resolved.exists(), f'{path.name}: missing {target}')

    def test_each_module_has_a_current_state_target_and_constraints(self):
        text = DOCUMENT.read_text()
        sections = re.split(r'^## ', text, flags=re.M)
        for module in MODULES:
            section = next(s for s in sections if s.splitlines()[0].endswith('、' + module))
            self.assertRegex(section, '已有实现|当前实现')
            self.assertIn('待实现', section)
            self.assertIn('约束', section)
            self.assertIn(f'| {module} |', (ROOT / '项目板块划分简要.md').read_text())

    def test_preserves_confirmed_rules_and_does_not_claim_pending_features_work(self):
        text = DOCUMENT.read_text()
        for requirement in (
            '中南大学计算机学院本科生', '由创作者自行输入', '写一个个性签名吧！',
            '竞赛、升学留学、实习就业、日常通知',
            '主表的逐项人工决定优先', 'C01', 'C11',
            '当时的列表没有执行这一排除标记', '后端没有读取 Q2/Q4',
            '社区占位入口', '服务端按四类筛选后再分页', '不延长固定到期时间',
            '资料和偏好写请求必须', '关注后端未像资料接口一样',
            '主表 `categories` 取值', 'A08 命中收益与专业',
        ):
            self.assertIn(requirement, text)

    def test_retired_engineering_docs_are_not_required_for_future_updates(self):
        text = DOCUMENT.read_text()
        self.assertIn('07—10 旧规范已删除', text)
        self.assertIn('后续统一更新本说明及板块划分简要', text)
        self.assertNotIn('07、08、09、10 必须', text)

    def test_competition_workbook_preserves_the_users_edited_file(self):
        workbook = ROOT / '计算机学院--三类竞赛分类表单.xlsx'
        self.assertEqual(hashlib.sha256(workbook.read_bytes()).hexdigest(),
                         '649633bb60765609b581d58d926c32deb71e9c48b66cf1c89be2b02816570503')


if __name__ == '__main__':
    unittest.main()
