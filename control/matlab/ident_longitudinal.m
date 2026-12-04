% IDENT_LONGITUDINAL  Longitudinal plant of Beatrix: PWM (%) -> forward speed (mm/s).
%
% Data: the CSV that the GUI "Planta" tab saves (todas.csv), with columns
%   rep, t_s, pwm_l_pct, pwm_r_pct, ..., v_long_mm_s, ...
% Tests: step (finalsteptest.csv) and PRBS / APRBS (todas.csv), 3 repetitions each.
%
% Results on the robot (ARX 3,3, d = 1, T = 10 ms):
%   step : Gp(z) = (0.2901 + 0.0017 z^-1 - 0.1305 z^-2) / (1 - 1.335 z^-1 + 0.4378 z^-2 - 0.0789 z^-3) z^-1
%          R^2 = 0.991,  DC gain = 6.75 mm/s per %
%   PRBS : Gp(z) = (0.3465 - 0.0503 z^-1 - 0.1688 z^-2) / (1 - 1.445 z^-1 + 0.6352 z^-2 - 0.1701 z^-3) z^-1
%          R^2 = 0.976,  DC gain = 6.34 mm/s per %
clear; close all; clc

file = "finalsteptest.csv";          % or "todas.csv" from a PRBS run
Data = readtable(file);
reps = unique(Data.rep);

% The team's version averages the repetitions first (they are identical on purpose:
% same seed, same input), then identifies one averaged record.
k  = Data.t_s(Data.rep == reps(1));
Ud = zeros(size(k));  Yd = zeros(size(k));
for r = reps.'
    D  = Data(Data.rep == r, :);
    n  = min(height(D), numel(k));
    Ud(1:n) = Ud(1:n) + (D.pwm_l_pct(1:n) + D.pwm_r_pct(1:n)) / 2 / numel(reps);
    Yd(1:n) = Yd(1:n) + D.v_long_mm_s(1:n) / numel(reps);
end

% Remove the initial operating point (we identify deviations)
U = Ud - Ud(1);
Y = Yd - Yd(1);

figure(1)
subplot(2,1,1); plot(k, U, 'b', 'LineWidth', 1.2); grid on
title('Input: PWM'); xlabel('Time (s)'); ylabel('PWM (%)')
subplot(2,1,2); plot(k, Y, 'r', 'LineWidth', 1.2); grid on
title('Output: longitudinal velocity'); xlabel('Time (s)'); ylabel('Velocity (mm/s)')

T = 0.01;  na = 3;  nb = 3;  d = 1;
[Gpz, Theta, R2] = arx_ls({U}, {Y}, {k}, T, na, nb, d);

disp('IDENTIFIED LONGITUDINAL PLANT:'); Gpz
fprintf('R2 = %.4f  (fit %.2f %%)\n', R2, 100 * R2);
fprintf('DC gain = %.2f mm/s per %% PWM\n', dcgain(Gpz));
disp('Poles:'); disp(pole(Gpz))

figure(2)
plot(k, Y, 'b', 'LineWidth', 1.5); hold on
plot(k, lsim(Gpz, U, k), 'r--', 'LineWidth', 1.5); grid on
title('Experimental vs identified model'); xlabel('Time (s)'); ylabel('Velocity (mm/s)')
legend('Experimental', 'ARX model')
