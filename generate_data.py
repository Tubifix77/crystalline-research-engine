import json, numpy as np

with open('lattice_state.json', 'r', encoding='utf-8') as f:
    data = json.load(f)

nodes = data.get('nodes', [])
emb = np.array([node['embedding'] for node in nodes])
# PCA via SVD
mean = emb.mean(axis=0)
centered = emb - mean
U, S, Vt = np.linalg.svd(centered, full_matrices=False)
components = Vt[:3]
emb3 = centered.dot(components.T)
node_embedding = {node['id']: emb3[i].tolist() for i, node in enumerate(nodes)}
# edge list
edges_dict = data.get('edges', {})
id_to_idx = {node['id']: i for i, node in enumerate(nodes)}
edge_list = []
for key in edges_dict:
    if '→' in key:
        a, b = key.split('→')
    elif '-\u003e' in key:
        a, b = key.split('-\u003e')
    else:
        continue
    edge_list.append([id_to_idx[a], id_to_idx[b]])

out = {
    'node_embedding': node_embedding,
    'edge_list': edge_list
}

with open('visualizer_data.json', 'w', encoding='utf-8') as f:
    json.dump(out, f, indent=2)
print('Generated visualizer_data.json with', len(nodes), 'nodes and', len(edge_list), 'edges')
