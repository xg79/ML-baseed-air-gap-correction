"""Re-export the existing route figure with embedded TrueType fonts.

Geometry, labels and styling reproduce the September 7 route renderer.
Only the PDF font embedding is changed; no experimental data are involved.
"""
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import numpy as np

plt.rcParams.update({'pdf.fonttype': 42, 'ps.fonttype': 42})


def sample_polyline(vertices, spacing=0.25):
    vertices = np.asarray(vertices, dtype=float)
    points = [vertices[0]]
    for start, end in zip(vertices[:-1], vertices[1:]):
        count = max(1, int(np.ceil(np.linalg.norm(end-start)/spacing)))
        points.extend(start + fraction*(end-start)
                      for fraction in np.linspace(0., 1., count+1)[1:])
    points = np.asarray(points)
    distance = np.r_[0., np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    return points, distance


def rectangular_spiral_vertices(bounds, pitch):
    left, right, bottom, top = map(float, bounds)
    center = ((left+right)/2., (bottom+top)/2.)
    vertices = [(left, top)]
    while right-left > 1e-9 and top-bottom > 1e-9:
        vertices.append((right, top))
        top -= pitch
        if top < bottom-1e-9:
            break
        vertices.append((right, bottom))
        right -= pitch
        if right < left-1e-9:
            break
        vertices.append((left, bottom))
        bottom += pitch
        if bottom > top+1e-9:
            break
        vertices.append((left, top))
        left += pitch
    if np.linalg.norm(np.asarray(vertices[-1])-center) > 1e-9:
        vertices.append(center)
    return np.asarray(vertices)


def main():
    zigzag = []
    for index, y in enumerate(np.linspace(10.5, -10.5, 12)):
        zigzag.extend([(-11., y), (11., y)] if index % 2 == 0
                      else [(11., y), (-11., y)])
    routes = [np.asarray(zigzag),
              rectangular_spiral_vertices((-11., 11., -10.5, 10.5), 21./11.),
              np.asarray([(-7., 7.), (-7., -7.), (7., -7.), (7., 7.),
                          (-3., 7.), (-3., -3.), (3., -3.), (3., 3.),
                          (3., 0.), (0., 0.)])]
    titles = ['(a) Zig-zag\n200-mm travel', '(b) Perimeter first\n200-mm travel',
              '(c) Inset path\n80-mm total']
    fig, axes = plt.subplots(1, 3, figsize=(3.45, 1.78), constrained_layout=True)
    for i, (ax, vertices, title, color) in enumerate(zip(
            axes, routes, titles, ['#2F6FB0', '#E68632', '#E68632'])):
        points, distance = sample_polyline(vertices)
        prefix = distance <= (200 if i < 2 else 80) + 1e-9
        if i < 2:
            ax.axhspan(-10.5, -7.8, color='#F7CFA8', alpha=.55, zorder=-2)
            ax.plot(points[:, 0], points[:, 1], color='#D0D0D0', lw=.8)
            ax.text(-10.2, -9.4, 'edge gap', fontsize=4.6, color='#8A4B18')
        else:
            ax.add_patch(Rectangle((-11, -11), 22, 22, fill=False,
                                   edgecolor='#A5A5A5', linewidth=.8, linestyle='--'))
        ax.plot(points[prefix, 0], points[prefix, 1], color=color, lw=1)
        ax.scatter(*points[0], s=10, color='#222222', zorder=3)
        ax.set_title(title, fontsize=5.9, pad=1)
        ax.set_xlim(-11.8, 11.8)
        ax.set_ylim(-11.8, 11.8)
        ax.set_aspect('equal')
        ax.set_xticks([-10, 0, 10])
        ax.set_yticks([-10, 0, 10])
        ax.tick_params(labelsize=4.7, length=1.5, pad=1)
        ax.set_xlabel('THz $x$ (mm)', fontsize=5, labelpad=1)
    axes[0].set_ylabel('THz $y$ (mm)', fontsize=5, labelpad=1)
    output = Path(__file__).resolve().parents[1]/'figures/route_selection.pdf'
    fig.savefig(output, dpi=300, bbox_inches='tight', pad_inches=.03)
    plt.close(fig)


if __name__ == '__main__':
    main()
