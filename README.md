# Crystalline Research Engine 🧬

A 3D crystalline lattice visualizer powered by Three.js with shockwave interactions and quantum-inspired concepts. This project creates an immersive visualization of interconnected knowledge domains including quantum computing, CRISPR genetics, battery technology, and philosophical contradictions.

## 🚀 Features

- **Interactive 3D Lattice** - Explore a 4×4×4 crystalline structure with embedded knowledge nodes
- **Shockwave Interactions** - Click anywhere to trigger expanding shockwave visualizations
- **Topic Color Coding** - Visual differentiation by knowledge domain:
  - 🟦 **Cyan** = Quantum Computing concepts
  - 🟩 **Green** = CRISPR/Gene editing themes  
  - 🟧 **Orange** = Battery/energy topics
  - 🔴 **Red** = Paradoxes/contradictions
- **Interactive Visualization** - Three.js is loaded from a CDN; an internet connection is required
- **Local File Serving** - Serve via `file://` protocol or lightweight HTTP server

## 📦 Installation

### Prerequisites
- Python 3.8+
- Node.js (optional, for development)

### Setup

1. **Clone the repository:**
   ```bash
   git clone <your-repo-url>
   cd crystalline-research-engine
   ```

2. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

3. **Generate lattice state (optional):**
   ```bash
   python visualize.py --save lattice_state.json
   ```

## 🎮 Usage

### Option 1: Local File Protocol (Offline)

```bash
python visualize.py --save lattice_state.json
python -m http.server 8000
# Open http://localhost:8000/visualizer.html
```

Serve the repository folder over HTTP (the visualizer fetches `lattice_state.json`):

### Option 2: Lightweight HTTP Server

```bash
cd C:\Users\tuebo\OneDrive\repos\2
python -m http.server 8000
# Navigate to: http://localhost:8000/visualizer.html
```

### Option 3: Full Demo

```bash
python demo.py
```

## 🎯 API

The Python module provides an interface for generating lattice states and managing research knowledge embeddings.

### Core Functions

```python
from cre import CrystallineEngine

# Create engine and generate lattice
engine = CrystallineEngine()
state = engine.generate_lattice(size=4, topics=['quantum', 'crispr', 'batteries'])

# Save state to JSON
with open('lattice_state.json', 'w') as f:
    import json
    json.dump(state, f)
```

### Module Architecture

- **`core_storage.py`** - Lattice data structures and persistence
- **`embedding.py`** - Concept embedding and similarity calculations
- **`interface.py`** - HTML/JS integration and visualizer loading
- **`ingestion_security.py`** - Content filtering and topic classification
- **`utils.py`** - Helper functions for geometry and math operations

## 🧪 Testing

Run the Playwright test suite:

```bash
pip install playwright
playwright install

python test_visualizer.py
```

Tests verify:
- Three.js and canvas initialization
- Node and edge counts from lattice_state.json
- Controls and edge visibility toggling
- Pointer interaction triggers a shockwave without JavaScript errors

## 📁 Project Structure

```
crystalline-research-engine/
├── src/cre/                 # Python modules
│   ├── __init__.py
│   ├── core_storage.py      # Lattice data models
│   ├── embedding.py         # Concept embeddings
│   ├── interface.py         # HTML integration
│   ├── ingestion_security.py
│   └── utils.py
├── visualizer.html          # Standalone 3D visualizer
├── visualize.py             # Lattice builder and JSON exporter
├── demo.py                  # Quick demo script
├── test_visualizer.py       # Playwright tests
├── README.md                # This file
├── requirements.txt         # Python dependencies
└── pyproject.toml           # Project configuration
```

## 🎨 Visual Components

### The Canvas
- **Loading Overlay** - Initial branding and transition effect
- **Lattice Container** - 4×4×4 crystal structure with embedded nodes
- **Shockwaves** - Ripples emanating from click/touch points
- **Legend** - Color-coded topic identification

### Three.js Features
- PBR materials for crystalline surfaces
- Particle-based shockwave propagation
- Interactive raycasting for click detection
- Smooth camera transitions and animations

## 🔧 Development

### Testing
```bash
pytest tests/              # Run pytest test suite
python test_visualizer.py  # Run Playwright browser tests
```

### Building
```bash
pip install build
python -m build           # Create distributable package
```

## 📝 License

This project is provided as-is for research and educational purposes.

## 🤝 Contributing

Contributions, issues, and feature requests are welcome! Feel free to check out [our Discord](#) if you want to chat about this project.

## 📧 Support

For support or inquiries, please email your preferred channel.

---

**Built with ❤️ using Three.js, Playwright, and Python 3**
