// SPDX-License-Identifier: UNLICENSED
pragma solidity 0.8.33;

interface AuthorityVersion {
    function version() external view returns (uint64);
}

interface ContractSignature {
    function isValidSignature(bytes32 digest, bytes calldata signature) external view returns (bytes4);
}

/// @notice Bind executor approval to the agreement, ledger, and authority version.
contract ExecutorAuthority {
    bytes4 public constant VALID = 0x1626ba7e;
    bytes32 private constant TYPE =
        keccak256("ExecutorApproval(uint256 chainId,address ledger,address executor,bytes32 agreement,uint64 version)");

    ContractSignature public immutable executor;
    AuthorityVersion public immutable authority;

    constructor(ContractSignature account, AuthorityVersion provider) {
        require(address(account).code.length != 0 && address(provider).code.length != 0);
        executor = account;
        authority = provider;
    }

    function digest(address ledger, bytes32 agreement, uint64 version) public view returns (bytes32) {
        return keccak256(abi.encode(TYPE, block.chainid, ledger, executor, agreement, version));
    }

    function accepts(address ledger, bytes32 agreement, uint64 version, bytes calldata signature)
        external view returns (bool)
    {
        try authority.version() returns (uint64 current) {
            if (current == 0 || current != version) return false;
        } catch {
            return false;
        }
        try executor.isValidSignature(digest(ledger, agreement, version), signature) returns (bytes4 verdict) {
            return verdict == VALID;
        } catch {
            return false;
        }
    }
}
