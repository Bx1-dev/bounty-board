import React from 'react';

/**
 * ClaimStatusCard
 *
 * Props:
 *  - status: string (e.g., 'claimed', 'unclaimed', 'solved')
 *  - bountyAmount: number (USD)
 *  - commissionRate: number (percentage, e.g., 10 for 10%)
 *  - assignee: string | null (GitHub username)
 *  - onClaim: () => void (optional callback for claim button)
 */
const ClaimStatusCard = ({
  status,
  bountyAmount,
  commissionRate,
  assignee = null,
  onClaim,
}) => {
  const commission = (bountyAmount * commissionRate) / 100;
  const netAmount = bountyAmount - commission;

  const statusLabel = {
    claimed: 'Claimed',
    unclaimed: 'Unclaimed',
    solved: 'Solved',
  }[status] || 'Unknown';

  return (
    <div
      className="max-w-md mx-auto bg-white rounded-xl shadow-md overflow-hidden md:max-w-2xl"
      aria-label="Claim status card"
    >
      <div className="md:flex">
        <div className="p-8 flex flex-col justify-between w-full">
          <div>
            <h2 className="text-xl font-semibold text-gray-900">{statusLabel}</h2>
            <p className="mt-2 text-sm text-gray-600">Bounty: ${bountyAmount.toFixed(2)}</p>
            <p className="text-sm text-gray-600">Commission ({commissionRate}%): ${commission.toFixed(2)}</p>
            <p className="text-sm text-gray-600">Net payout: ${netAmount.toFixed(2)}</p>
            {assignee && (
              <p className="mt-2 text-sm text-gray-600">Assignee: <a href={`https://github.com/${assignee}`} className="text-blue-600 hover:underline">{assignee}</a></p>
            )}
          </div>
          {status === 'unclaimed' && onClaim && (
            <button
              onClick={onClaim}
              className="mt-4 inline-flex items-center px-4 py-2 border border-transparent text-sm font-medium rounded-md shadow-sm text-white bg-indigo-600 hover:bg-indigo-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-indigo-500"
            >
              Claim
            </button>
          )}
        </div>
      </div>
    </div>
  );
};

export default ClaimStatusCard;
