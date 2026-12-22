from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from hypothesis import given, settings, strategies as st

from fem_coz import dat_oku, von_mises

stress = st.integers(-2000, 2000)


@settings(max_examples=40, derandomize=True, deadline=None)
@given(st.lists(stress, min_size=6, max_size=6), stress)
def test_von_mises_deviatoric_norm(values, pressure):
    x, y, z, a, b, c = values
    tensor = np.array([[x, a, c], [a, y, b], [c, b, z]], dtype=float)
    dev = tensor - np.eye(3) * np.trace(tensor) / 3
    expected = np.sqrt(1.5) * np.linalg.norm(dev)
    shifted = [x + pressure, y + pressure, z + pressure, a, b, c]
    np.testing.assert_allclose(von_mises(np.array([values, shifted], float)),
                               [expected, expected], atol=1e-9)


@settings(max_examples=24, derandomize=True, deadline=None)
@given(st.tuples(stress, stress, stress), st.integers(1, 99999), st.booleans())
def test_dat_force_and_volume(force, volume, blank):
    gap = "\n" if blank else ""
    row = " ".join(f"{n:.6E}" for n in force)
    with TemporaryDirectory() as folder:
        path = Path(folder) / "result.dat"
        path.write_text(f"total force\n{gap}{row}\nTotal volume\n{volume:.6E}\n")
        reaction, actual = dat_oku(path)
    np.testing.assert_array_equal(reaction, force)
    assert actual == volume
