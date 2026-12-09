"""Package canonical governance templates without a second checked-in copy."""
from pathlib import Path
import shutil
from setuptools import setup
from setuptools.command.build_py import build_py


class WithGovernanceTemplates(build_py):
    def run(self):
        super().run()
        source = Path(__file__).parent / "governance"
        destination = Path(self.build_lib) / "devgov" / "templates" / "governance"
        shutil.copytree(source, destination, dirs_exist_ok=True)


setup(cmdclass={"build_py": WithGovernanceTemplates})
