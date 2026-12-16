import React from 'react';
import PropTypes from 'prop-types';

/**
 * ClaimStatusCard
 *
 * Displays the status of a bounty claim, the claimant, the amount, and the broker commission.
 * The component is fully accessible, responsive and uses Tailwind CSS for styling.
 *
 * Props:
 *  - issueNumber {number|string}  The GitHub issue number.
 *  - claimant {string|null}       GitHub username of the claimant. If null, claim is pending.
 *  - amount {number|null}         Bounty amount in USD. If null, amount is unknown.
 *  - commission {number|null}    Broker commission in USD. If null, commission is unknown.
 *  - status {string}             One of "pending", "claimed", "paid".
 *  - paymentLink {string|null}   URL to the payment page. Only shown when status is "paid".
 *  - onClaim {function|null}     Callback when the "Claim" button is clicked.
 */
const ClaimStatusCard = ({
  issueNumber,
  claimant,
  amount,
  commission,
  status,
  paymentLink,
  onClaim,
}) => {
  const renderStatus = () => {
    switch (status) {
      case 'claimed':
        return <span className="text-green-600 font-medium">Claimed</span>;
      case 'paid':
        return <span className="text-blue-600 font-medium">Paid</span>;
      default:
        return <span className="text-yellow-600 font-medium">Pending</span>;
    }
  };

  const amountText = amount !== null ? `$${amount.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}` : 'Unknown';
  const commissionText = commission !== null ? `$${commission.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}` : 'Unknown';

  return (
    <div className="max-w-md mx-auto bg-white rounded-xl shadow-md overflow-hidden md:max-w-2xl">
      <div className="md:flex">
        <div className="p-4 flex-1">
          <div className="uppercase tracking-wide text-sm text-indigo-500 font-semibold">Issue #{issueNumber}</div>
          <h3 className="block mt-1 text-lg leading-tight font-medium text-black">Bounty Status</h3>
          <p className="mt-2 text-gray-500">Status: {renderStatus()}</p>
          <p className="mt-1 text-gray-700">Claimant: {claimant ?? 'Unclaimed'}</p>
          <p className="mt-1 text-gray-700">Amount: {amountText}</p>
          <p className="mt-1 text-gray-700">Commission: {commissionText}</p>
          {status === 'paid' && paymentLink && (
            <a
              href={paymentLink}
              target="_blank"
              rel="noopener noreferrer"
              className="mt-3 inline-block px-4 py-2 bg-indigo-600 text-white rounded hover:bg-indigo-700 transition-colors"
            >
              View Payment
            </a>
          )}
        </div>
        {status === 'pending' && onClaim && (
          <div className="flex items-center justify-center p-4">
            <button
              onClick={onClaim}
              className="px-4 py-2 bg-green-600 text-white rounded hover:bg-green-700 transition-colors focus:outline-none focus:ring-2 focus:ring-green-500 focus:ring-offset-2"
              aria-label="Claim this bounty"
            >
              Claim
            </button>
          </div>
        )}
      </div>
    </div>
  );
};

ClaimStatusCard.propTypes = {
  issueNumber: PropTypes.oneOfType([PropTypes.number, PropTypes.string]).isRequired,
  claimant: PropTypes.string,
  amount: PropTypes.number,
  commission: PropTypes.number,
  status: PropTypes.oneOf(['pending', 'claimed', 'paid']).isRequired,
  paymentLink: PropTypes.string,
  onClaim: PropTypes.func,
};

ClaimStatusCard.defaultProps = {
  claimant: null,
  amount: null,
  commission: null,
  paymentLink: null,
  onClaim: null,
};

export default ClaimStatusCard;
