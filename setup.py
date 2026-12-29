from setuptools import setup, find_packages

setup(
    name="crystalline-research-engine",
    version="0.1.0",
    author="Your Name",
    packages=find_packages(where="src"),
    package_dir={"": "src"},
    install_requires=[
        "python-dateutil>=2.8.0",
        "pillow>=10.0.0", 
        "numpy>=1.24.0",
    ],
    extras_require={
        "dev": [
            "playwright>=1.40.0",
            "pytest>=7.0.0",
        ]
    },
)
