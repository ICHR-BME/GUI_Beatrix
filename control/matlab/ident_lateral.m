% IDENT_LATERAL  Lateral plant of Beatrix: differential PWM (%) -> yaw rate (deg/s).
%
% Input  u = (pwm_r - pwm_l) / 2      (the "delta" of the fishhook / double lane tests)
% Output y = yaw_rate_dps             (gyroscope, MPU6050)
% Each repetition builds its own regression matrix; they are stacked and solved together.
%
% Results on the robot (ARX 3,3, d = 1, T = 10 ms):
%   fishhook   : Gp(z) = (-0.0924 + 0.3160 z^-1 - 0.1706 z^-2) / (1 - 1.846 z^-1 + 1.351 z^-2 - 0.4804 z^-3) z^-1
%                R^2 = 0.898,  DC gain = 2.15 deg/s per %   (poles 0.960, 0.443 ± 0.552i)
%   double lane: Gp(z) = (0.4417 - 1.005 z^-1 + 0.6187 z^-2) / (1 - 2.053 z^-1 + 1.693 z^-2 - 0.593 z^-3) z^-1
%                R^2 = 0.601,  DC gain = 1.18 deg/s per %   (sine input never settles: weaker fit)
%
% What it told us for the controller: 1 unit of w (100 % differential) turns the car
% about 2.15 * 100 deg/s = 3.8 rad/s, while ideal wheel kinematics predict 7.6 rad/s,
% so the rear wheels slip ~50 %. That number is hh_wg in the heading hold.
clear; close all; clc

file = "fishhook.csv";               % or "doublelane.csv"
Data = readtable(file);
reps = unique(Data.rep);
D1 = Data(Data.rep == reps(1), :);
T  = median(diff(D1.t_s));           % 0.01 s

Ucell = {}; Ycell = {}; Tcell = {};
for r = 1:numel(reps)
    D = sortrows(Data(Data.rep == reps(r), :), 't_s');
    Ud = (D.pwm_r_pct - D.pwm_l_pct) / 2;    % lateral input: differential PWM
    Yd = D.yaw_rate_dps;                      % lateral output: gyro yaw rate
    Ucell{r} = Ud - Ud(1);                    %#ok<SAGROW>
    Ycell{r} = Yd - Yd(1);                    %#ok<SAGROW>
    Tcell{r} = D.t_s;                         %#ok<SAGROW>
end

[Gpz, Theta, R2] = arx_ls(Ucell, Ycell, Tcell, T, 3, 3, 1);

disp('IDENTIFIED LATERAL PLANT:'); Gpz
fprintf('R2 = %.4f  (fit %.2f %%)\n', R2, 100 * R2);
fprintf('DC gain = %.2f deg/s per %% differential PWM\n', dcgain(Gpz));
disp('ARX coefficients [a1 a2 a3 b0 b1 b2]:'); disp(Theta.')
disp('Poles:'); disp(pole(Gpz)); disp('Zeros:'); disp(zero(Gpz))

figure(1)
for r = 1:numel(reps)
    subplot(numel(reps), 1, r)
    plot(Tcell{r}, Ycell{r}, 'b', 'LineWidth', 1.2); hold on
    plot(Tcell{r}, lsim(Gpz, Ucell{r}, Tcell{r}), 'r--', 'LineWidth', 1.2); grid on
    title(['Repetition ', num2str(reps(r))]); xlabel('Time (s)'); ylabel('Yaw rate (deg/s)')
    legend('Experimental', 'ARX model')
end
sgtitle('Lateral plant: experimental vs model')
