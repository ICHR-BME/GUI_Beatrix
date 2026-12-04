function [Gpz, Theta, R2] = arx_ls(Ucell, Ycell, Tcell, T, na, nb, d)
% ARX_LS  Identify a discrete ARX model by least squares (the method used for Beatrix).
%
%   y(n) = -a1 y(n-1) - ... - a_na y(n-na) + b0 u(n-d) + ... + b_{nb-1} u(n-d-nb+1)
%
%   Gp(z) = (b0 + b1 z^-1 + ... ) / (1 + a1 z^-1 + ... ) * z^-d
%
% Inputs (cell arrays, one cell per repetition, offsets already removed):
%   Ucell{r}  input  (PWM %, or differential PWM %)
%   Ycell{r}  output (mm/s, or deg/s)
%   Tcell{r}  time   (s)
%   T         sampling time (s), 0.01 for the 100 Hz log of the STM32
%   na, nb, d model orders and input delay (Beatrix: 3, 3, 1)
%
% Every repetition builds its own regression matrix and they are stacked, so the least
% squares fit uses all of them at once (same code as the team's step/PRBS/fishhook scripts).

    Xall = [];
    Yall = [];
    n0 = max(na, d + nb - 1) + 1;           % first sample with a full past

    for r = 1:numel(Ycell)
        U = Ucell{r};
        Y = Ycell{r};
        N = length(Y);
        X = zeros(N - n0 + 1, na + nb);
        for n = n0:N
            row = n - n0 + 1;
            for i = 1:na                    % previous outputs
                X(row, i) = -Y(n - i);
            end
            for j = 0:nb-1                  % previous inputs (with delay d)
                X(row, na + j + 1) = U(n - d - j);
            end
        end
        Xall = [Xall; X];                   %#ok<AGROW>
        Yall = [Yall; Y(n0:N)];             %#ok<AGROW>
    end

    % Least squares: Theta = (X'X)^-1 X'Y
    Theta = (Xall' * Xall) \ (Xall' * Yall);

    a = Theta(1:na).';
    b = Theta(na+1:end).';
    z = tf('z', T);
    num = 0; den = 1;
    for j = 1:nb, num = num + b(j) * z^(-(j-1)); end
    for i = 1:na, den = den + a(i) * z^(-i); end
    Gpz = num / den * z^(-d);

    % Fit over all repetitions: R^2 = 1 - SSres / SStot
    Ym = []; Ye = [];
    for r = 1:numel(Ycell)
        Ym = [Ym; lsim(Gpz, Ucell{r}, Tcell{r})];   %#ok<AGROW>
        Ye = [Ye; Ycell{r}];                         %#ok<AGROW>
    end
    R2 = 1 - sum((Ye - Ym).^2) / sum((Ye - mean(Ye)).^2);
end
