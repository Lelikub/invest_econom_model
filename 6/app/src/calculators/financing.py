"""SPV and equity ledger with base financing and optional standby/contingency."""
import numpy as np

from ..models import FinancingFlows
from .cashflows import TaxCalculator, discount


class DebtWaterfall:
    def calculate(self, data, flows, *, flat_tax=False, contingency=0.0, facility=0.0):
        loan, policy, reserve = data.financing, data.financing.dividend_policy, data.reserve
        capex, base = flows.capex.sum(axis=1), flows.active_base.sum(axis=1)
        ebit, ebitda = flows.ebit.sum(axis=1), flows.ebitda.sum(axis=1)
        n, horizon = capex.shape
        years = np.arange(horizon)
        draw = base * loan.debt_share_of_total_base_capex
        equity = base - draw
        equity[:, 0] += loan.initial_cash_equity_buffer + contingency
        grace = loan.grace_period_years
        repayment = (years >= grace) & (years < grace + loan.repayment_years)
        installment = draw.sum(axis=1) / loan.repayment_years
        principal = installment[:, None] * repayment
        closing = np.maximum(np.cumsum(draw - principal, axis=1), 0)
        closing[:, years >= grace + loan.repayment_years - 1] = 0
        opening = np.column_stack((np.zeros(n), closing[:, :-1]))
        interest = opening * loan.interest_rate

        standby_draw = np.zeros_like(capex)
        fee = np.zeros_like(capex)
        raw_overrun = capex - base
        if reserve.standby_overrun_basis == "annual_positive_overrun":
            request = np.maximum(raw_overrun, 0)
        else:
            request = np.zeros_like(capex)
            end = reserve.standby_availability_years
            request[:, end - 1] = np.maximum(raw_overrun[:, :end].sum(axis=1), 0)
        cumulative_draw = np.zeros(n)
        for t in range(reserve.standby_availability_years):
            standby_draw[:, t] = np.minimum(request[:, t], np.maximum(facility - cumulative_draw, 0))
            cumulative_draw += standby_draw[:, t]
            fee[:, t] = np.maximum(facility - cumulative_draw, 0) * reserve.standby_facility_commitment_fee
        standby_repay = (years >= grace) & (years < grace + reserve.standby_repayment_years)
        standby_principal = cumulative_draw[:, None] / reserve.standby_repayment_years * standby_repay
        standby_opening = np.column_stack((np.zeros(n), np.maximum(
            np.cumsum(standby_draw - standby_principal, axis=1)[:, :-1], 0)))
        standby_opening[:, years >= grace + reserve.standby_repayment_years] = 0
        standby_interest = standby_opening * reserve.standby_facility_drawn_rate
        service = interest + principal + standby_interest + standby_principal
        tax = TaxCalculator.evaluate(ebit - interest - standby_interest - fee,
                                     data.meta.tax_rate, flat_tax)
        operations = ebitda - tax - fee
        cfads = operations - np.maximum(raw_overrun - standby_draw, 0) * (years < grace)
        dscr = np.divide(cfads, service, out=np.full_like(service, np.nan), where=service > 0)
        cash = np.zeros_like(capex)
        dividends = np.zeros_like(capex)
        balance = np.zeros(n)
        for t in years:
            balance += equity[:, t] + draw[:, t] + standby_draw[:, t] + operations[:, t]
            balance -= capex[:, t] + service[:, t]
            if t == policy.terminal_cash_sweep_year:
                dividends[:, t] = np.maximum(balance, 0)
            elif t < grace:
                if policy.allow_dividends_during_grace:
                    dividends[:, t] = np.where(
                        np.isnan(dscr[:, t]) | (dscr[:, t] >= loan.covenant_dscr_lockup),
                        np.maximum(balance - policy.minimum_cash_balance, 0), 0)
            else:
                dividends[:, t] = np.where(
                    dscr[:, t] >= loan.covenant_dscr_lockup,
                    np.maximum(balance - policy.minimum_cash_balance, 0), 0)
            balance -= dividends[:, t]
            cash[:, t] = balance
        fcfe = dividends - equity
        window = np.where(repayment & np.isfinite(dscr), dscr, np.inf)
        minimum_year = np.argmin(window, axis=1)
        minimum = window[np.arange(n), minimum_year]
        minimum_year = np.where(np.isfinite(minimum), minimum_year, -1)
        minimum = np.where(np.isfinite(minimum), minimum, np.nan)
        return FinancingFlows(opening, draw, interest, principal, closing, equity, tax,
                              cfads, service, dscr, cash, dividends, fcfe, standby_draw, fee,
                              standby_interest, standby_principal, discount(fcfe, loan.cost_of_equity),
                              minimum, minimum_year, minimum < loan.covenant_dscr_lockup,
                              minimum < loan.default_dscr_threshold, np.any(cash < 0, axis=1))
