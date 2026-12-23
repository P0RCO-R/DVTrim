// Optional p0-5 probe.  Verifies the matrix constant identity claimed by
// check_output_math.py (fixed rgb_to_yuv = BT.709 primaries-derived luma
// weights scaled to 10-bit limited range) and prints the decoded constants.
// Compile/run from /mnt/data/DV/DVTrim:
//   g++ -std=c++20 -O2 -I. /mnt/data/DV/work/p0_5_output_l5_audit/scripts/probe_fixed_matrix.cpp -o /tmp/p05_probe
//   /tmp/p05_probe
#include "cm29_fixed.hpp"

#include <cmath>
#include <cstdio>

int main() {
    const auto &ft = dvtrim::cm29::fixed_tables();
    const auto &m = ft.rgb_to_yuv;
    std::printf("rgb_to_yuv:\n");
    for (int r = 0; r < 3; ++r) {
        std::printf("  %.10g %.10g %.10g\n", m[r][0], m[r][1], m[r][2]);
    }
    std::printf("out_scale=%g out_off=%g y_off_out=%g u_off_out=%g v_off_out=%g out_min=%g out_max=%g\n",
                ft.c.out_scale, ft.c.out_off, ft.c.y_off_out, ft.c.u_off_out,
                ft.c.v_off_out, ft.c.out_min, ft.c.out_max);
    std::printf("bt1886_scale=%g bt1886_off=%g rgb_lo=%g rgb_hi=%g\n",
                ft.c.bt1886_scale, ft.c.bt1886_off, ft.c.rgb_lo, ft.c.rgb_hi);
    // Limited 10-bit BT.709 from exact BT.709 primaries weights (D65).
    const double kr = 0.21263900587151036, kg = 0.7151686787677559,
                 kb = 0.07219231536073371;
    const double sy = 876.0 / 1023.0, sc = 896.0 / 1023.0;
    const double e[3][3] = {{sy * kr, sy * kg, sy * kb},
                            {-sc * kr / (2 * (1 - kb)), -sc * kg / (2 * (1 - kb)), sc * 0.5},
                            {sc * 0.5, -sc * kg / (2 * (1 - kr)), -sc * kb / (2 * (1 - kr))}};
    double worst = 0.0;
    for (int r = 0; r < 3; ++r)
        for (int c = 0; c < 3; ++c)
            worst = std::fmax(worst, std::fabs(double(m[r][c]) - e[r][c]));
    std::printf("max|matrix - BT.709 limited(10-bit)| = %.3g\n", worst);
    return worst < 1e-6 ? 0 : 1;
}
