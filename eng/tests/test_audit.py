"""Exercise complete source scope, including auxiliary outputs and overlapping exclusions."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('turtlepath_audit', Path(__file__).parents[1] / 'audit.py')
AUDIT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUDIT)


class CompleteAuditScopeTests(unittest.TestCase):
    """An auxiliary package must neither disappear nor duplicate a restored project."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.paths = ['src/Core/Core.csproj', 'docs/Guide/Guide.csproj',
                      'app/Payload/Payload.csproj', 'tests/Tests/Tests.csproj']
        self.inventory = {
            'packages': [{'project': self.paths[0]}],
            'auxiliaryPackages': [{'project': self.paths[1]}, {'project': self.paths[2]}],
            'excludedProjects': [self.paths[2], self.paths[3]],
            'verificationProjects': list(self.paths),
        }
        for relative in self.paths:
            path = self.root / relative
            path.parent.mkdir(parents=True)
            path.write_text('<Project />')
            (path.parent / 'obj').mkdir()
            self.assets(relative, str(path.resolve()), ['net10.0'])
        (self.root / 'eng').mkdir()
        self.save_inventory()
        self.patch = patch.object(AUDIT, 'ROOT', self.root)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def save_inventory(self):
        (self.root / 'eng/package-inventory.json').write_text(json.dumps(self.inventory))

    def assets(self, relative, project_path, targets):
        path = self.root / relative
        (path.parent / 'obj/project.assets.json').write_text(json.dumps({
            'project': {'restore': {'projectPath': project_path, 'originalTargetFrameworks': targets}}}))

    @staticmethod
    def report(scope):
        return {'version': 1, 'projects': [{'path': path, 'frameworks': [
            {'framework': target} for target in sorted(targets)]} for path, targets in scope.items()]}

    def test_auxiliary_documentation_and_overlapping_payload_exclusion_are_audited_once(self):
        self.assets(self.paths[0], str((self.root / self.paths[0]).resolve()), ['net9.0', 'net10.0'])
        scope = AUDIT.restored_projects()
        self.assertEqual({str((self.root / value).resolve()) for value in self.paths}, set(scope))
        report = self.report(scope)
        self.assertEqual({'projects': 4, 'frameworks': 5, 'vulnerabilities': 0},
                         AUDIT.qualify_reports(report, report, scope))

    def test_declared_auxiliary_package_cannot_be_removed_from_verification(self):
        self.inventory['verificationProjects'].remove(self.paths[1])
        self.save_inventory()
        with self.assertRaisesRegex(ValueError, 'every declared package'):
            AUDIT.restored_projects()

    def test_duplicate_verification_identity_is_rejected(self):
        self.inventory['verificationProjects'].append(self.paths[0])
        self.save_inventory()
        with self.assertRaisesRegex(ValueError, 'Duplicate source projects'):
            AUDIT.restored_projects()

    def test_missing_auxiliary_assets_are_rejected(self):
        (self.root / self.paths[1]).parent.joinpath('obj/project.assets.json').unlink()
        with self.assertRaises(FileNotFoundError):
            AUDIT.restored_projects()

    def test_assets_must_belong_to_the_exact_project(self):
        self.assets(self.paths[1], str((self.root / self.paths[0]).resolve()), ['net10.0'])
        with self.assertRaisesRegex(ValueError, 'identity differs'):
            AUDIT.restored_projects()

    def test_assets_must_have_frameworks(self):
        self.assets(self.paths[1], str((self.root / self.paths[1]).resolve()), [])
        with self.assertRaisesRegex(ValueError, 'Restored frameworks'):
            AUDIT.restored_projects()

    def test_filtered_report_cannot_omit_the_auxiliary_project(self):
        scope = AUDIT.restored_projects()
        filtered = self.report(scope)
        filtered['projects'].pop(1)
        with self.assertRaisesRegex(ValueError, 'scope differs'):
            AUDIT.qualify_reports(filtered, self.report(scope), scope)

    def test_auxiliary_transitive_vulnerability_blocks_qualification(self):
        scope = AUDIT.restored_projects()
        filtered = self.report(scope)
        filtered['projects'][1]['frameworks'][0]['transitivePackages'] = [
            {'id': 'Vulnerable.Tool', 'vulnerabilities': [{'severity': 'Moderate'}]}]
        with self.assertRaisesRegex(ValueError, 'vulnerabilities block'):
            AUDIT.qualify_reports(filtered, self.report(scope), scope)


if __name__ == '__main__':
    unittest.main()
