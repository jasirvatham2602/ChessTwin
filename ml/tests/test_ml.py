import json
import subprocess
import sys
from pathlib import Path

import chess
import numpy as np
import pytest
import torch

from repcoach_ml.dataset import build, split_of
from repcoach_ml.encode import encode_board, encode_rating
from repcoach_ml.model import PositionEncoder
from repcoach_ml.train import auc, calibration_error

DEMO = Path(__file__).resolve().parents[2] / "services" / "api" / "app" / "data" / "demo.ndjson"


def test_board_is_seen_from_the_side_to_move():
    b = chess.Board()
    b.push_san("e4")
    black_view = encode_board(b)
    mirror = chess.Board()
    mirror.push_san("e4")
    mirrored = mirror.mirror()  # same position with colors swapped: White to move, pawn on e5
    assert np.array_equal(black_view, encode_board(mirrored))
    assert encode_board(chess.Board())[0, 1].sum() == 8  # own pawns on the second rank
    assert encode_rating(1900)[0] == pytest.approx(1.0)


def test_auc():
    assert auc(np.array([0, 0, 1, 1]), np.array([0.1, 0.2, 0.8, 0.9])) == 1.0
    assert auc(np.array([0, 1, 0, 1]), np.array([0.5, 0.5, 0.5, 0.5])) == 0.5


def test_split_is_by_game_and_stable():
    assert split_of("game-1", 0.2) == split_of("game-1", 0.2)
    share = np.mean([split_of(f"g{i}", 0.2) == "val" for i in range(2000)])
    assert 0.15 < share < 0.25


def test_dataset_from_demo(tmp_path):
    meta = build([DEMO], tmp_path, max_positions=3000, sample_rate=1.0, shard_size=1000, val_fraction=0.2, seed=0)
    assert meta["positions"]["train"] + meta["positions"]["val"] >= 3000
    shard = np.load(next(tmp_path.glob("train-*.npz")))
    assert shard["planes"].shape[1:] == (18, 8, 8) and shard["planes"].dtype == np.uint8
    assert set(np.unique(shard["mistake"])) <= {0, 1}
    assert ((shard["win"] >= 0) & (shard["win"] <= 1)).all()


def test_train_export_and_onnx_parity(tmp_path):
    data, run = tmp_path / "data", tmp_path / "run"
    build([DEMO], data, max_positions=2500, sample_rate=1.0, shard_size=5000, val_fraction=0.2, seed=0)
    subprocess.run(
        [sys.executable, "-m", "repcoach_ml.train", str(data), str(run), "--epochs", "1", "--channels", "8", "--blocks", "1"],
        check=True, cwd=Path(__file__).resolve().parents[1], capture_output=True,
    )
    report = json.loads((run / "metrics.json").read_text())
    assert 0 <= report["final"]["mistake_auc"] <= 1 and "rating_only_mistake_auc" in report
    assert "mistake_calibration_error" in report["final"]
    assert (run / "encoder.onnx").exists() and not (run / "encoder.onnx.data").exists()

    from repcoach_ml.infer import Encoder

    ckpt = torch.load(run / "encoder.pt")
    model = PositionEncoder(ckpt["channels"], ckpt["blocks"])
    model.load_state_dict(ckpt["state_dict"])
    model.eval()
    boards = [chess.Board(), chess.Board("r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3")]
    out = Encoder(run / "encoder.onnx").run(boards, [1500, 2100])
    with torch.no_grad():
        planes = torch.from_numpy(np.stack([encode_board(b) for b in boards]).astype(np.float32))
        rating = torch.from_numpy(np.stack([encode_rating(r) for r in (1500, 2100)]))
        _, _, m = model(planes, rating)
    assert out["embedding"].shape == (2, 128)
    assert np.allclose(out["mistake"], torch.sigmoid(m).numpy(), atol=1e-4)


def test_calibration_error():
    rng = np.random.default_rng(0)
    p = rng.uniform(0, 1, 20000)
    y = (rng.uniform(0, 1, 20000) < p).astype(float)
    assert calibration_error(y, p) < 0.02  # calibrated
    assert calibration_error(y, np.clip(p + 0.3, 0, 1)) > 0.2  # inflated, like a re-weighted loss


def test_graph_round_trip_and_edges():
    from repcoach_ml.graph import MAX_PIECES, board_from_planes, encode_graph

    b = chess.Board("r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 3 3")  # Black to move
    rebuilt = board_from_planes(encode_board(b))
    assert rebuilt.board_fen() == b.mirror().board_fen()  # seen from the side to move
    nodes, adj, mask = encode_graph(chess.Board())
    assert mask.sum() == 32 and nodes.shape[0] == MAX_PIECES
    assert adj[0].sum() == 0  # nothing attacks an enemy piece in the start position
    assert adj[1].sum() > 0  # plenty of pieces defend each other


def test_graph_encoder_shapes():
    from repcoach_ml.graph import GraphEncoder, graphs_from_planes

    planes = np.stack([encode_board(chess.Board()), encode_board(chess.Board("8/8/4k3/8/8/4K3/4P3/8 w - - 0 1"))])
    nodes, adj, mask = (torch.from_numpy(x) for x in graphs_from_planes(planes))
    e, w, m = GraphEncoder(dim=16, layers=2)(nodes, adj, mask, torch.zeros(2, 2))
    assert e.shape == (2, 128) and w.shape == (2,) and m.shape == (2,)


def test_kmeans_finds_separated_groups():
    from repcoach_ml.cluster import kmeans, name_cluster

    rng = np.random.default_rng(0)
    x = np.concatenate([rng.normal(0, 0.1, (100, 4)), rng.normal(5, 0.1, (100, 4))])
    _, labels = kmeans(x, 2)
    assert len(set(labels[:100])) == 1 and len(set(labels[100:])) == 1 and labels[0] != labels[150]
    assert name_cluster({"pieces": 8, "queens_on": 0, "locked_center": 0, "open_files": 3, "opposite_kings": 0}) == "Endgame, open files"


def test_gnn_training_and_clustering_cli(tmp_path):
    data = tmp_path / "data"
    build([DEMO], data, max_positions=1500, sample_rate=1.0, shard_size=5000, val_fraction=0.2, seed=0)
    root = Path(__file__).resolve().parents[1]
    run = lambda *a: subprocess.run([sys.executable, "-m", *a], check=True, cwd=root, capture_output=True)  # noqa: E731
    run("repcoach_ml.train", str(data), str(tmp_path / "gnn"), "--arch", "gnn", "--epochs", "1", "--channels", "8", "--blocks", "1")
    assert json.loads((tmp_path / "gnn" / "metrics.json").read_text())["args"]["arch"] == "gnn"
    run("repcoach_ml.train", str(data), str(tmp_path / "cnn"), "--epochs", "1", "--channels", "8", "--blocks", "1")
    run("repcoach_ml.cluster", str(tmp_path / "cnn"), str(data), "--k", "4")
    clusters = json.loads((tmp_path / "cnn" / "clusters.json").read_text())
    assert len(clusters["centroids"]) == 4 and all(c["name"] for c in clusters["clusters"])


_PGN = """[Event "Rated Blitz game"]
[Site "https://lichess.org/aaaa"]
[WhiteElo "1500"]
[BlackElo "1600"]

1. e4 { [%eval 0.3] } 1... e5 { [%eval 0.25] } 2. Nf3 { [%eval 0.3] } 2... Nc6 { [%eval 0.2] } 1-0

[Event "Rated Blitz game"]
[Site "https://lichess.org/bbbb"]
[WhiteElo "1500"]
[BlackElo "1600"]

1. d4 d5 2. c4 1-0

[Event "Rated Blitz game"]
[Site "https://lichess.org/cccc"]
[WhiteElo "1700"]
[BlackElo "1650"]

1. c4 { [%eval 0.1] } 1... e5 { [%eval 0.2] } 2. Nc3 { [%eval 0.1] } 0-1
"""


def test_pgn_reader_skips_games_without_evals_and_survives_a_cut_off_download(tmp_path):
    import zstandard

    from repcoach_ml.dataset import games_from_pgn

    full = tmp_path / "full.pgn.zst"
    # Large enough to span several compressed blocks, like the real monthly files.
    full.write_bytes(zstandard.ZstdCompressor().compress(_PGN.encode() * 2000))
    games = list(games_from_pgn(full))
    assert len(games) == 4000  # the game without evals is skipped
    assert games[0][1] == ["e4", "e5", "Nf3", "Nc6"] and games[0][2] == [30, 25, 30, 20]
    assert (games[0][3], games[0][4]) == (1500, 1600)

    cut = tmp_path / "cut.pgn.zst"
    data = full.read_bytes()
    cut.write_bytes(data[: int(len(data) * 0.8)])  # a download stopped partway
    partial = list(games_from_pgn(cut))
    assert 0 < len(partial) < 4000


def test_policy_end_to_end(tmp_path):
    import json as _json

    import chess
    import onnxruntime as ort
    import zstandard

    from repcoach_ml.policy import build, legal_indices, move_index, rating_planes, train

    pgn = ""
    for i in range(60):
        pgn += f'[Event "Rated Blitz game"]\n[Site "https://lichess.org/g{i}"]\n[WhiteElo "{1400 + i}"]\n[BlackElo "1500"]\n[TimeControl "300+0"]\n\n'
        pgn += "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 6. Re1 b5 7. Bb3 d6 1-0\n\n"
    src = tmp_path / "g.pgn.zst"
    src.write_bytes(zstandard.ZstdCompressor().compress(pgn.encode()))
    meta = build([src], tmp_path / "data", max_positions=10_000, per_game=6, val_fraction=0.2, seed=0, progress_every=0)
    assert meta["games"] == 60 and meta["positions"] == 360

    # Move indices are legal moves of the side to move, mirrored for Black.
    b = chess.Board()
    assert move_index(chess.Move.from_uci("e2e4"), chess.WHITE) in legal_indices(b)
    b.push_san("e4")
    assert move_index(chess.Move.from_uci("e7e5"), chess.BLACK) == move_index(chess.Move.from_uci("e2e4"), chess.WHITE)

    m = train(tmp_path / "data", tmp_path / "run", epochs=40, channels=8, blocks=1, batch=64, lr=1e-2, seed=0)
    assert m["final"]["top1"] > 0.3  # one repeated game: learnable
    assert _json.loads((tmp_path / "run" / "metrics.json").read_text())["params"] > 0

    sess = ort.InferenceSession(str(tmp_path / "run" / "policy.onnx"), providers=["CPUExecutionProvider"])
    from repcoach_ml.encode import encode_board

    planes = encode_board(chess.Board())[None].astype(np.float32)
    logits, emb = sess.run(["logits", "embedding"], {"planes": planes, "rating": rating_planes(1500)[None]})
    assert logits.shape == (1, 4096) and emb.shape == (1, 128)
    # After training on 1.e4 games, e2e4 should be the top legal move from the start.
    legal = legal_indices(chess.Board())
    assert max(legal, key=lambda i: logits[0, i]) == move_index(chess.Move.from_uci("e2e4"), chess.WHITE)
