"""Train a compact neural field on procedural light patterns. No downloaded assets."""

import json
from pathlib import Path
import torch
from torch import nn


def sample(n):
    px, py, t = torch.rand(3, n)
    x, y = px * 2 - 1, py * 2 - 1
    a, b = torch.sin(t * 6.283185), torch.cos(t * 6.283185)
    d = (x - 0.72 * a) ** 2 + 0.8 * (y + 0.7 * b) ** 2
    w = y - 0.42 * x - 0.26 * a
    target = (
        0.1
        + 0.65 * torch.exp(-d * 1.65)
        + 0.26 * torch.exp(-16 * w * w)
        + 0.14 * torch.cos(11 * w)
    )
    return torch.stack([x, y, a, b], 1), target.clamp(0, 1).unsqueeze(1)


def main():
    torch.manual_seed(10)
    torch.set_num_threads(2)
    net = nn.Sequential(
        nn.Linear(4, 24),
        nn.Tanh(),
        nn.Linear(24, 16),
        nn.Tanh(),
        nn.Linear(16, 1),
        nn.Sigmoid(),
    )
    opt = torch.optim.Adam(net.parameters(), lr=0.008)
    valid, target = sample(4096)

    def error():
        return round(float((net(valid) - target).abs().mean().detach()), 5)

    before = error()
    for i in range(2400):
        x, y = sample(512)
        opt.zero_grad()
        (net(x) - y).square().mean().backward()
        opt.step()
    data = dict(
        seed=10,
        steps=2400,
        validation_mae=[before, error()],
        layers=[p.detach().numpy().tolist() for p in net.parameters()],
    )
    print(data["validation_mae"])
    Path("business/background.json").write_text(
        json.dumps(data, separators=(",", ":")) + "\n"
    )


if __name__ == "__main__":
    main()
